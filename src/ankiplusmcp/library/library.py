"""The library facade used by the server (and later the worker): tier-1 maps, search and reads."""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import threading
import time
from pathlib import Path

from ..store import DomainError
from . import messages
from . import parse as parse_mod
from .catalog import Catalog, filename_title as _filename_title, is_placeholder
from .index import Index
from .parse import _parse, default_ocr, queue
from .pdfmap import build_headings, captions, chapters, page_map, pdf_page_for, printed_page
from .textclean import page_text, strip_page_number_lines

log = logging.getLogger(__name__)

THROTTLE = 30.0
MAX_PAGES = 300
_SEP = " › "
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
_PAGES = re.compile(r"^\s*(pdf:)?\s*(\d{1,5})\s*(?:[-–]\s*(\d{1,5}))?\s*$", re.IGNORECASE)
_TITLE_CAP = 120  # with library_map's limit of 200 rows, worst case stays under 64,000 characters
_SNIPPET_CAP = 300


def _quality(n_pages: int, needs: int, repaired: bool) -> str:
    if n_pages and needs / n_pages < 0.10:
        return "good"
    return "spaced" if repaired else "partial"


def _find(text: str, title: str, start: int = 0) -> int | None:
    """Position of `title` in `text`, ignoring case and whitespace; None when absent."""
    chars = [c for c in title if not c.isspace()]
    if not chars:
        return None
    m = re.compile(r"\s*".join(re.escape(c) for c in chars), re.IGNORECASE).search(text, start)
    return m.start() if m else None


def _ancestors(headings: list[dict], i: int) -> list[dict]:
    chain = [headings[i]]
    level = headings[i]["level"]
    for h in reversed(headings[:i]):
        if h["level"] < level:
            chain.append(h)
            level = h["level"]
    return list(reversed(chain))


def _enclosing(headings: list[dict], pdf: int) -> int | None:
    best = None
    for i, h in enumerate(headings):
        if h["pdf_page"] > pdf:
            break
        if h["end_page"] >= pdf:
            best = i
    return best


def _path(headings: list[dict], i: int | None) -> str:
    return "" if i is None else _SEP.join(h["title"] for h in _ancestors(headings, i))


def _next(offset: int, limit: int, total: int):
    return offset + limit if offset + limit < total else None


DEFAULT_TEXT_SECONDS = 0.05
DEFAULT_OCR_SECONDS = 2.0
# Bump when the book map (headings, page numbers, captions) changes: mapped books are mapped again on
# the next refresh, keeping their OCR'd pages and the parsed state of chapters whose pages are unchanged.
MAP_VERSION = 2
MAX_RATE_SECONDS = 30.0  # a stored rate above this per page came from a stall; parse.py no longer records one


_CLOUD_DIRS = ("Library/CloudStorage", "Library/Mobile Documents")
COPY_KEEP_FREE = 10 * 1024 ** 3  # never let a book copy leave less than this free on the disk


def is_cloud_synced(path: str) -> bool:
    """A file kept by a sync app (Google Drive, iCloud, Dropbox, OneDrive), which may take it offline."""
    home = Path(os.path.expanduser("~"))
    p = Path(path)
    return (any(p.is_relative_to(home / d) for d in _CLOUD_DIRS)
            or "GoogleDrive" in p.parts or any(part.startswith("GoogleDrive-") for part in p.parts))


class Library:
    def __init__(self, root: Path, folders: list[Path], settings_path: Path, open_doc=None, ocr=None):
        self.root = Path(root)
        self.folders = [Path(f).expanduser().resolve() for f in folders]
        self.settings_path = Path(settings_path)
        self.catalog = Catalog(self.root)
        self._index: Index | None = None
        self._open = open_doc
        self._start_lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._again = False
        self._result: dict = {"mapped": [], "unreadable_books": []}
        self._last: float | None = None
        self._unreachable: list[str] = []
        self._fetching: list[str] = []
        self._maps: dict[str, tuple[int, dict]] = {}
        self.ocr = ocr or default_ocr
        self._cloud = is_cloud_synced
        self._ondemand_lock = threading.Lock()
        self._ondemand: threading.Thread | None = None
        self._ondemand_again = False
        self._background: threading.Thread | None = None
        self._bg_stop = threading.Event()

    # -- state -------------------------------------------------------------
    @property
    def index(self) -> Index:
        if self._index is None:  # created lazily so a library that is never used writes nothing
            self._index = Index(self.root / "index.sqlite")
        return self._index

    def _settings(self):
        from ..settings import load_library_settings
        try:
            return load_library_settings(self.settings_path)
        except ValueError:
            log.warning("library settings unreadable; treating as not set up")
            return None

    def _books(self) -> list[dict]:
        books = list(self.catalog.load()["books"].values())
        return sorted(books, key=lambda r: ((r.get("subject") or "").lower(), r["title"].lower()))

    # -- refresh and mapping -------------------------------------------------
    def refresh(self, force: bool = False, wait: float | None = 8.0) -> dict:
        """Start a background rescan-and-map when due, then wait at most `wait` seconds (None: until done).

        Never blocks longer than `wait`: tools serve whatever state is ready and status() reports progress.
        """
        with self._start_lock:  # guards only the thread start, never the mapping itself
            thread = self._thread
            running = thread is not None and thread.is_alive()
            if running:
                if force:
                    self._again = True
            else:
                now = time.monotonic()
                due = force or self._last is None or now - self._last >= THROTTLE
                if due:
                    self._last = now
                    self._again = False
                    thread = self._thread = threading.Thread(target=self._run, daemon=True, name="library-refresh")
                    thread.start()
                    running = True
        if not running:
            return {"skipped": True, "running": False}
        thread.join(wait)
        return {**self._result, "running": thread.is_alive()}

    def _run(self) -> None:
        while True:
            try:
                self._result = self._refresh_once()
            except Exception:
                log.exception("library refresh failed")
                self._result = {"mapped": [], "unreadable_books": [], "error": True}
            with self._start_lock:
                if not self._again:
                    self._thread = None  # a later refresh starts a fresh thread
                    return
                self._again = False

    def _refresh_once(self) -> dict:
        if not self.folders and not self.catalog.path.exists():
            return {"mapped": [], "unreadable_books": []}
        out = self.catalog.rescan(self.folders, on_drop=self.index.drop_book)
        self._unreachable = [Path(p).name or str(p) for p in out["unreachable"] if Path(p) in self.folders]
        books = self.catalog.load()["books"]
        known = {r["id"] for r in books.values()}
        if known:  # an empty (or unreadable) catalog never wipes the index
            for orphan in self.index.books() - known:  # left behind by a book that changed during a parse
                self.index.drop_book(orphan)
        by_path = {r["path"]: r for r in books.values()}
        self._fetching = [by_path[p]["title"] if p in by_path else _filename_title(p)
                          for p in out["unreachable"] if Path(p) not in self.folders]
        for key, rec in books.items():  # a hashed book that Drive has downloaded again
            if rec["status"] == "not_downloaded" and rec["sha256"]:
                try:
                    if not is_placeholder(os.stat(rec["path"])):
                        self._set(key, rec["sha256"], status="pending")
                except OSError:
                    pass
        out["mapped"], out["unreadable_books"] = [], []
        fresh = set(out["new"]) | set(out["changed"])
        for key, rec in list(self.catalog.load()["books"].items()):
            if rec["status"] == "mapped" and rec.get("map_version", 1) != MAP_VERSION:
                if self._map_book(key, rec) == "mapped":
                    out["mapped"].append(rec["id"])
                continue
            if rec["status"] != "pending":
                continue
            if rec["id"] not in fresh and (self.root / "books" / rec["id"] / "map.json").is_file() and rec["chapters"]:
                self._set(key, rec["sha256"], status="mapped")  # back from missing: map still valid
                continue
            result = self._map_book(key, rec)
            if result == "mapped":
                out["mapped"].append(rec["id"])
            elif result == "unreadable":
                out["unreadable_books"].append(rec["id"])
        return out

    def _set(self, key: str, sha: str | None, **fields) -> bool:
        with self.catalog.update() as state:
            rec = state["books"].get(key)
            if rec is None or rec["sha256"] != sha:
                return False  # changed meanwhile; the next refresh deals with it
            rec.update(fields)
            return True

    def local_copy(self, rec: dict) -> Path:
        return self.root / "books" / rec["id"] / "book.pdf"

    def readable_path(self, rec: dict) -> str:
        """The library's own copy of a cloud-synced book when it has one, else the book where it is."""
        copy = self.local_copy(rec)
        return str(copy) if rec.get("id") and copy.is_file() else rec["path"]

    def _copy_in(self, rec: dict) -> None:
        """Copy a downloaded cloud-synced book into the library, so Drive taking it offline, a slow
        Drive read or a privacy prompt for the Drive folder never stops reading it. Keyed by the
        book's hash: a changed book is a new record with its own copy, and a dropped one takes its
        copy with it. A failed copy (a full disk) just means the book is read where it is."""
        copy = self.local_copy(rec)
        if copy.is_file() or not self._cloud(rec["path"]):
            return
        copy.parent.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(copy.parent).free - os.stat(rec["path"]).st_size < COPY_KEEP_FREE:
            log.warning("not copying book %s into the library: the disk is nearly full", rec["id"])
            return
        tmp = copy.with_name(f"book.pdf.{os.getpid()}.{threading.get_ident()}.tmp")
        try:
            shutil.copyfile(rec["path"], tmp)
            os.replace(tmp, copy)
        except PermissionError:
            tmp.unlink(missing_ok=True)
            raise
        except OSError:
            log.warning("could not copy book %s into the library; reading it in place", rec["id"], exc_info=True)
            tmp.unlink(missing_ok=True)

    def _map_book(self, key: str, rec: dict) -> str:
        import pymupdf
        book = rec["id"]
        try:
            if not self.local_copy(rec).is_file() and is_placeholder(os.stat(rec["path"])):
                self._set(key, rec["sha256"], status="not_downloaded")  # never open a Drive placeholder
                return "not_downloaded"
            self._copy_in(rec)
            doc = (self._open or pymupdf.open)(self.readable_path(rec))
            try:
                if not doc.is_pdf or doc.page_count < 1:
                    raise ValueError("not a readable PDF")
                texts: dict[int, str] = {}
                rows: list[tuple[int, str, str]] = []
                repaired = False
                for n in range(1, doc.page_count + 1):
                    text, origin = page_text(doc[n - 1])
                    text = strip_page_number_lines(text)
                    texts[n] = text
                    rows.append((n, origin, text))
                    repaired |= origin == "repaired"
                heads = build_headings(doc)
                pmap = page_map(doc)
                caps = captions(doc, texts)
                count = doc.page_count
            finally:
                doc.close()
        except Exception:
            log.warning("could not map book %s", book, exc_info=True)
            self._set(key, rec["sha256"], status="unreadable")
            return "unreadable"
        ocrd = {r["pdf_page"]: r["text"] for r in self.index.pages(book, 1, count) if r["origin"] == "ocr"}
        rows = [(n, "ocr", ocrd[n]) if origin == "none" and n in ocrd else (n, origin, text)
                for n, origin, text in rows]
        needs = [n for n, origin, _ in rows if origin == "none"]
        parsed = {(c["pdf_start"], c["pdf_end"]) for c in rec.get("chapters") or [] if c.get("state") == "parsed"}
        chs = [{**c, "state": "parsed" if (c["pdf_start"], c["pdf_end"]) in parsed else "mapped"}
               for c in chapters(heads, count)]
        folder = self.root / "books" / book
        folder.mkdir(parents=True, exist_ok=True)
        tmp = folder / f"map.json.{os.getpid()}.{threading.get_ident()}.tmp"
        tmp.write_text(json.dumps({"headings": heads, "page_map": pmap, "captions": caps}), "utf-8")
        os.replace(tmp, folder / "map.json")
        self._maps.pop(book, None)
        self.index.replace_map(book, heads, caps)
        self.index.replace_pages(book, rows)
        self._set(key, rec["sha256"], status="mapped", pages=count, chapters=chs, needs_parse=needs,
                  text_quality=_quality(count, len(needs), repaired), map_version=MAP_VERSION)
        return "mapped"

    def _map(self, book: str) -> dict:
        path = self.root / "books" / book / "map.json"
        try:
            stamp = path.stat().st_mtime_ns
        except OSError:
            return {"headings": [], "page_map": [], "captions": []}
        cached = self._maps.get(book)
        if cached and cached[0] == stamp:
            return cached[1]
        data = json.loads(path.read_text("utf-8"))
        self._maps[book] = (stamp, data)
        return data

    # -- tier 2: chapter parsing ---------------------------------------------------
    def want(self, book_id: str, chapters: list[int]) -> None:
        """Put chapters at the front of the parse queue (kept in library.json, so the helper sees them)."""
        with self.catalog.update() as state:
            wanted = state.setdefault("wanted", [])
            for n in chapters:
                if [book_id, int(n)] not in wanted:
                    wanted.append([book_id, int(n)])

    def parse_next(self, cancel=lambda: False, only_wanted: bool = False):
        """Parse the first chapter in queue order that no one else is parsing; None when nothing is left."""
        state = self.catalog.load()
        wanted = [tuple(w) for w in state.get("wanted", [])]
        items = queue(state, self._settings(), wanted, ocr_ok=parse_mod.have_ocr())
        if only_wanted:
            items = [i for i in items if i in set(wanted)]
        for book_id, n in items:
            if cancel():
                return None
            outcome = _parse(self, book_id, n, self.ocr, cancel)
            if outcome in ("locked", "already", "gone", "denied"):
                continue  # someone else has it, it changed, or access was refused: try the next one
            return book_id, n
        return None

    def recheck_denied(self, log=None) -> None:
        """Books this reader was refused earlier: if the student has since allowed access, read them again.

        Only the reader that parses (the overnight worker, or the in-server fallback when no helper is
        installed) calls this, because the permission that matters is its own. A rescan never clears it.
        """
        for key, rec in self.catalog.load()["books"].items():
            if rec.get("status") != "access_denied" or not rec.get("chapters"):
                continue
            try:
                if is_placeholder(os.stat(rec["path"])):  # never open a Drive placeholder
                    continue
                with open(rec["path"], "rb"):
                    pass
            except OSError:
                continue
            if self._set(key, rec["sha256"], status="mapped") and log is not None:
                log(f"book {rec['id']}: access allowed again")

    def _start_ondemand(self) -> None:
        with self._ondemand_lock:
            if self._ondemand is not None and self._ondemand.is_alive():
                self._ondemand_again = True  # the running thread looks at the wanted list once more
                return
            self._ondemand_again = False
            self._ondemand = threading.Thread(target=self._run_ondemand, daemon=True, name="library-ondemand")
            self._ondemand.start()

    def _run_ondemand(self) -> None:
        while True:
            try:
                while self.parse_next(only_wanted=True) is not None:
                    pass
            except Exception:
                log.exception("on-demand parse failed")
            with self._ondemand_lock:
                if not self._ondemand_again:
                    return
                self._ondemand_again = False

    # -- in-server fallback and the overnight helper --------------------------------
    def start_background(self, cancel=lambda: False, pause: float = 1.0, idle: float = 60.0) -> threading.Thread:
        """Parse the queue in a low-priority daemon thread while the server runs (no helper installed).

        One chapter, then a `pause`; when the queue is empty, look again every `idle` seconds (books
        mapped later). Stops on `cancel()` or stop_background(). One thread at a time.
        """
        with self._ondemand_lock:
            if self._background is not None and self._background.is_alive():
                return self._background
            self._bg_stop.clear()
            stop = lambda: self._bg_stop.is_set() or cancel()
            self._background = threading.Thread(target=self._run_background, args=(stop, pause, idle),
                                                daemon=True, name="library-background")
            self._background.start()
            return self._background

    def stop_background(self) -> None:
        self._bg_stop.set()

    def _run_background(self, stop, pause: float, idle: float) -> None:
        errors = 0
        checked = 0.0
        while not stop():
            if time.monotonic() - checked >= idle:
                checked = time.monotonic()
                try:
                    self.recheck_denied()
                except Exception:
                    log.exception("could not recheck refused books")
            if self.refreshing():  # wait for the mapping to settle before reading chapters
                self._bg_stop.wait(min(idle, 1.0))
                continue
            try:
                got = self.parse_next(stop)
                errors = 0
            except Exception:
                errors += 1
                log.exception("background parse failed")
                got = None
                if errors >= 3:
                    errors = 0
                    self._bg_stop.wait(idle)
                    continue
            if stop():
                return
            self._bg_stop.wait(pause if got is not None else idle)

    def start_overnight_reading(self, home=None, python: str | None = None, platform: str | None = None,
                                run=None) -> dict:
        """Install the macOS helper and start a first pass now; otherwise fall back to reading in the server."""
        import subprocess
        import sys
        from . import helper
        out = helper.install(self.root, home or Path.home(), python=python or sys.executable,
                             platform=platform or sys.platform, run=run or subprocess.run)
        if out["installed"]:
            self.stop_background()  # the helper reads from now on
            helper.request_first_pass(self.root, run=run or subprocess.run)
            return {"installed": True, "message": messages.overnight_ready()}
        self.start_background()
        return {"installed": False, "message": messages.overnight_fallback()}

    # -- status ----------------------------------------------------------------
    def refreshing(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def summary(self) -> dict:
        books = [r for r in self.catalog.load()["books"].values() if r["status"] != "missing"]
        return {"books": len(books), "setup_needed": self._settings() is None}

    def save_settings(self, **changes) -> dict:
        """Merge settings (None values are ignored); the first study_mode sets a matching conflict rule."""
        from ..settings import save_library_settings
        changes = {k: v for k, v in changes.items() if v is not None}
        mode = changes.get("study_mode")
        current = self._settings()
        if mode in ("slides", "books") and "conflict_rule" not in changes \
                and (current is None or current.conflict_rule is None):
            changes["conflict_rule"] = "slides" if mode == "slides" else "book"
        if "current_subjects" in changes:
            changes["current_subjects"] = tuple(changes["current_subjects"])
        save_library_settings(self.settings_path, **changes)
        return self.status()

    def _estimate(self, state: dict, mapped: list[dict]) -> str | None:
        # parse.py records state["rates"][kind] (seconds per page) and [kind + "_pages"] for kind
        # "layer" and "ocr"; a measured rate counts even when it is 0 (text pages cost nothing).
        rates = state.get("rates") or {}

        def rate(kind: str, default: float) -> float:
            value = rates.get(kind)
            measured = isinstance(value, (int, float)) and rates.get(f"{kind}_pages", 0) > 0
            return float(value) if measured and value <= MAX_RATE_SECONDS else default
        text_rate = rate("layer", DEFAULT_TEXT_SECONDS)
        ocr_rate = rate("ocr", DEFAULT_OCR_SECONDS)
        seconds, any_left = 0.0, False
        for r in mapped:
            left = [c for c in r["chapters"] if c["state"] == "mapped"]  # failed ones are not promised
            pages = sum(c["pdf_end"] - c["pdf_start"] + 1 for c in left)
            if not pages:
                continue
            any_left = True
            ocr = len({p for p in r.get("needs_parse", []) if any(c["pdf_start"] <= p <= c["pdf_end"] for c in left)})
            seconds += ocr * ocr_rate + max(pages - ocr, 0) * text_rate
        return messages.reading_estimate(seconds) if any_left else None

    def status(self) -> dict:
        state = self.catalog.load()
        cfg = self._settings()
        books = self._books()
        needs: list[str] = [messages.setup_needed()] if cfg is None else []
        if not self.folders:
            needs.append(messages.no_folder())
        needs += [messages.unreachable(f) for f in self._unreachable]
        needs += [messages.still_fetching(t) for t in self._fetching]
        for r in books:
            sentence = {"not_downloaded": messages.not_downloaded, "unreadable": messages.unreadable,
                        "access_denied": messages.access_denied, "missing": messages.missing}.get(r["status"])
            if sentence:
                needs.append(sentence(r["title"]))
        if cfg is not None and cfg.study_mode == "both" and cfg.conflict_rule is None:
            needs.append(messages.conflict_rule_missing())
        mapped = [r for r in books if r["status"] == "mapped"]
        failed = {r["id"]: [c for c in r["chapters"] if c["state"] == "failed"] for r in mapped}
        if any(failed.values()):
            ocr_ok = parse_mod.have_ocr()
            for r in mapped:
                if failed[r["id"]]:
                    no_engine = not ocr_ok and any(c.get("ocr_missing") for c in failed[r["id"]])
                    needs.append((messages.ocr_missing if no_engine else messages.chapters_unreadable)(r["title"]))
        # failed chapters are not promised for tonight or "when you need it"; they are retried later
        unparsed = any(c["state"] == "mapped" for r in mapped for c in r["chapters"])
        pending = sum(1 for r in books if r["status"] == "pending")
        if not self.folders:
            message = messages.no_folder()
        elif self.refreshing() or pending:
            message = messages.getting_ready(len(mapped), len(mapped) + pending)
        elif cfg is None:
            message = messages.setup_needed()
        else:
            message = messages.ready(len(mapped), tonight=unparsed and bool(state["helper"].get("installed")))
            partial = sum(1 for r in mapped if r.get("text_quality") == "partial"
                          and any(c["state"] == "mapped" for c in r["chapters"]))
            if partial:
                message += " " + messages.headings_only(partial)
        return {
            "setup_needed": cfg is None,
            "settings": None if cfg is None else {k: list(v) if isinstance(v, tuple) else v for k, v in vars(cfg).items()},
            "folders": [str(f) for f in self.folders],
            "books": [{"book": r["id"], "title": r["title"], "subject": r.get("subject"), "pages": r.get("pages"),
                       "status": r["status"],
                       "chapters_parsed": sum(1 for c in r["chapters"] if c["state"] == "parsed"),
                       "chapters_failed": sum(1 for c in r["chapters"] if c["state"] == "failed"),
                       "chapters_total": len(r["chapters"]),
                       "searchable": r["status"] == "mapped" and r.get("text_quality") in ("good", "spaced")}
                      for r in books],
            "message": message,
            "estimate": self._estimate(state, mapped),
            "needs_you": needs,
        }

    # -- lookups ---------------------------------------------------------------
    def resolve_book(self, book: str) -> dict:
        books = self._books()
        query = (book or "").strip()
        q = query.casefold()
        for r in books:
            if r["id"] == query or r["title"].casefold() == q:
                return r
        matches = [r for r in books if q and q in r["title"].casefold()]
        present = [r for r in matches if r["status"] != "missing"]
        if len(present) == 1 or (len(matches) == 1 and not present):
            return (present or matches)[0]
        remedy = "Use one of these titles or the book id from library_status."
        if present or len(matches) > 1:
            raise DomainError("BOOK", messages.ambiguous_book(query, [r["title"] for r in (present or matches)]), remedy)
        raise DomainError("BOOK", messages.unknown_book(query, [r["title"] for r in books]), remedy)

    def _usable(self, book: str) -> dict:
        rec = self.resolve_book(book)
        status = rec["status"]
        if status == "mapped":
            return rec
        if status == "not_downloaded":
            raise DomainError("NOT_DOWNLOADED", messages.not_downloaded(rec["title"]), "Ask me again once it has downloaded.")
        if status == "pending":
            raise DomainError("PENDING", messages.still_pending(rec["title"]), "Ask me again in a moment.")
        sentence = {"missing": messages.missing, "access_denied": messages.access_denied}.get(status, messages.unreadable)
        raise DomainError(status.upper(), sentence(rec["title"]), "Pick another book from library_status for now.")

    @staticmethod
    def _parsed(rec: dict, pdf: int) -> bool:
        return any(c["pdf_start"] <= pdf <= c["pdf_end"] and c["state"] == "parsed" for c in rec["chapters"])

    def _heading_index(self, heads: list[dict], section: str) -> int:
        for i, h in enumerate(heads):
            if h["id"] == section:
                return i
        raise DomainError("SECTION", messages.unknown_section(), "Call library_map to see its sections.")

    def map(self, book: str, section: str | None = None, depth: int = 2, offset: int = 0, limit: int = 100) -> dict:
        rec = self._usable(book)
        m = self._map(rec["id"])
        heads, pmap = m["headings"], m["page_map"]
        if section is None:
            top = min((h["level"] for h in heads), default=1)
            chosen = [h for h in heads if h["level"] < top + depth]
        else:
            i = self._heading_index(heads, section)
            base = heads[i]["level"]
            chosen = [heads[i]]
            for h in heads[i + 1:]:
                if h["level"] <= base:
                    break
                if h["level"] <= base + depth:
                    chosen.append(h)
        page = chosen[offset:offset + limit]
        return {"book": rec["id"], "title": rec["title"],
                "headings": [{"id": h["id"], "level": h["level"], "title": h["title"][:_TITLE_CAP],
                              "pdf_page": h["pdf_page"], "printed": printed_page(pmap, h["pdf_page"]),
                              "parsed": self._parsed(rec, h["pdf_page"])} for h in page],
                "total": len(chosen), "next_offset": _next(offset, limit, len(chosen))}

    def search(self, query: str, book: str | None = None, offset: int = 0, limit: int = 20) -> dict:
        clean = _CONTROL.sub(" ", query or "")
        book_id = self.resolve_book(book)["id"] if book else None
        hits, total = self.index.search(clean, book_id, offset, limit)
        titles = {r["id"]: r["title"] for r in self._books()}
        out = []
        for h in hits:
            m = self._map(h["book"])
            heads = m["headings"]
            if h["kind"] == "heading":
                i = next((j for j, x in enumerate(heads) if x["id"] == h["ref"]), None)
            else:
                i = _enclosing(heads, h["pdf_page"])
            out.append({"book": h["book"], "title": titles.get(h["book"], ""), "section_path": _path(heads, i),
                        "pdf_page": h["pdf_page"], "printed": printed_page(m["page_map"], h["pdf_page"]),
                        "kind": h["kind"], "snippet": (h["snippet"] or "")[:_SNIPPET_CAP]})
        return {"hits": out, "total": total, "next_offset": _next(offset, limit, total)}

    def figures(self, book: str, section: str | None = None, offset: int = 0, limit: int = 20) -> dict:
        rec = self._usable(book)
        m = self._map(rec["id"])
        caps = m["captions"]
        if section is not None:
            h = m["headings"][self._heading_index(m["headings"], section)]
            caps = [c for c in caps if h["pdf_page"] <= c["pdf_page"] <= h["end_page"]]
        pmap = m["page_map"]
        rows = [{"figure": f"{rec['id']}:{c['label']}", "label": c["label"], "caption": c["text"],
                 "pdf_page": c["pdf_page"], "printed": printed_page(pmap, c["pdf_page"])} for c in caps]
        return {"figures": rows[offset:offset + limit], "total": len(rows), "next_offset": _next(offset, limit, len(rows))}

    def figure(self, figure: str) -> tuple[dict, dict, dict]:
        """(book record, caption, page map) for a figure id from figures(); a plain error when unknown."""
        book, sep, label = (figure or "").partition(":")
        remedy = "Call list_book_figures to see the figure ids."
        if not sep or not label:
            raise DomainError("FIGURE", messages.unknown_figure(), remedy)
        rec = self._usable(book)
        m = self._map(rec["id"])
        cap = next((c for c in m["captions"] if c["label"] == label), None)
        if cap is None:
            raise DomainError("FIGURE", messages.unknown_figure(), remedy)
        return rec, cap, m["page_map"]

    def _range(self, rec: dict, m: dict, section: str | None, pages: str | None):
        """(first, last, start_title, stop_title, heading index) in PDF pages."""
        heads, count = m["headings"], rec["pages"]
        if section is not None and pages is not None:
            raise DomainError("INPUT", "Ask for a section or a page range, not both.", "Drop one of them and ask again.")
        if section is not None:
            i = self._heading_index(heads, section)
            h = heads[i]
            nxt = next((x for x in heads[i + 1:] if x["level"] <= h["level"]), None)
            last = max(h["pdf_page"], nxt["pdf_page"]) if nxt else h["end_page"]
            n = h["end_page"] - h["pdf_page"] + 1
            if n > MAX_PAGES:
                raise DomainError("RANGE", messages.section_too_long(n), "Call library_map on it.")
            return h["pdf_page"], min(last, count), h["title"], (nxt["title"] if nxt else None), i
        if pages is None:
            raise DomainError("INPUT", messages.nothing_to_read(), "Give a section id from library_map or a page range.")
        mt = _PAGES.match(pages)
        if not mt:
            raise DomainError("RANGE", messages.bad_pages(), 'Use printed pages like "1040-1052", or "pdf:12-20" for PDF pages.')
        a, b = int(mt.group(2)), int(mt.group(3) or mt.group(2))
        if not mt.group(1):
            pa, pb = pdf_page_for(m["page_map"], a), pdf_page_for(m["page_map"], b)
            if pa is None or pb is None:
                raise DomainError("RANGE", messages.page_not_found(a if pa is None else b),
                                  'Use PDF pages instead, like "pdf:12-20".')
            a, b = pa, pb
        if a < 1 or b < a or b > count:
            raise DomainError("RANGE", messages.bad_pages(), f"Use pages between 1 and {count} in PDF numbering.")
        if b - a + 1 > MAX_PAGES:
            raise DomainError("RANGE", messages.range_too_long(b - a + 1), "Ask for a smaller range.")
        return a, b, None, None, _enclosing(heads, a)

    def read(self, book: str, section: str | None = None, pages: str | None = None,
             offset: int = 0, limit: int = 12000) -> dict:
        rec = self._usable(book)
        m = self._map(rec["id"])
        first, last, start_title, stop_title, hi = self._range(rec, m, section, pages)
        pmap = m["page_map"]
        rows = {r["pdf_page"]: r for r in self.index.pages(rec["id"], first, last)}
        parts, missing = [], []
        for n in range(first, last + 1):
            row = rows.get(n)
            if row is None or row["origin"] == "none":
                missing.append(n)
                continue
            text = row["text"] or ""
            begin = 0
            if start_title and n == first:
                begin = _find(text, start_title) or 0
            if stop_title and n == last:
                cut = _find(text, stop_title, begin + len(start_title) if n == first else 0)
                if cut is not None:
                    text = text[:cut]
            text = text[begin:].strip()
            printed = printed_page(pmap, n)
            marker = f"[p. {printed}]" if printed is not None else f"[pdf p. {n}]"
            parts.append(f"{marker}\n{text}")
        full = "\n\n".join(parts)
        pf, pl = printed_page(pmap, first), printed_page(pmap, last)
        out = {"book": rec["id"], "title": rec["title"], "section_path": _path(m["headings"], hi),
               "pdf_pages": [first, last], "printed_pages": [pf, pl] if pf is not None and pl is not None else None,
               "text": full[offset:offset + limit], "total_chars": len(full),
               "next_offset": _next(offset, limit, len(full)), "missing_pages": missing, "parsing": False}
        if missing:
            todo = sorted({c["n"] for c in rec["chapters"] for p in missing
                           if c["pdf_start"] <= p <= c["pdf_end"] and c["state"] == "mapped"})
            if todo:
                self.want(rec["id"], todo)
                self._start_ondemand()
                a, b = min(missing), max(missing)
                pa, pb = printed_page(pmap, a), printed_page(pmap, b)
                if pa is not None and pb is not None:
                    a, b = pa, pb
                out["parsing"] = True
                out["message"] = messages.parsing_now(rec["title"], a, b)
            else:
                out["message"] = messages.pages_without_text()
        return out
