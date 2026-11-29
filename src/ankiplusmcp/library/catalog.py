"""The book catalog: discovery, Drive placeholders, hashing and rescans.

Books are read-only. A Google Drive placeholder (SF_DATALESS) is never hashed
or opened, because that would trigger a download.
"""
from __future__ import annotations

import hashlib
import contextlib
import json
import os
import re
import shutil
import threading
import time
from pathlib import Path
from typing import Callable

from filelock import FileLock

DATALESS = 0x40000000
_BLOCK = 1024 * 1024


def is_placeholder(st) -> bool:
    return bool(getattr(st, "st_flags", 0) & DATALESS)


def sha256_file(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(_BLOCK):
            h.update(block)
    return h.hexdigest()


def _walk(folder: Path, stat) -> list[dict]:
    stat(folder)  # fail (or hang) here when the folder itself is unreachable
    out: list[dict] = []
    for root, dirs, files in os.walk(folder, onerror=lambda e: None):
        dirs[:] = sorted(d for d in dirs if not d.startswith((".", "_")))
        for name in sorted(files):
            if name.startswith((".", "_")) or not name.lower().endswith(".pdf"):
                continue
            p = Path(root) / name
            try:
                st = stat(p)
            except OSError:
                continue
            out.append({"path": str(p), "size": st.st_size, "mtime": st.st_mtime,
                        "placeholder": is_placeholder(st)})
    return out


def discover(folders: list[Path], budget: float = 10.0, stat=os.stat) -> tuple[list[dict], list[Path]]:
    """Walk each folder in a daemon thread; folders not done within `budget` seconds are unreachable."""
    jobs = []
    for folder in folders:
        box: dict = {}

        def run(folder=folder, box=box):
            try:
                box["books"] = _walk(Path(folder), stat)
            except Exception as exc:  # unreadable folder: report as unreachable
                box["error"] = exc

        t = threading.Thread(target=run, daemon=True, name="library-discover")
        t.start()
        jobs.append((folder, t, box))
    deadline = time.monotonic() + budget
    books: list[dict] = []
    unreachable: list[Path] = []
    seen: set[str] = set()
    for folder, t, box in jobs:
        t.join(max(0.0, deadline - time.monotonic()))
        if t.is_alive() or "books" not in box:
            unreachable.append(folder)
            continue
        for b in box["books"]:
            if b["path"] not in seen:
                seen.add(b["path"])
                books.append(b)
    return books, unreachable


_SEPARATOR = re.compile(r"(?:(?<=\s)|^)-+|-+(?=\s|$)")  # a dash run that stands apart from a word


def filename_title(path) -> str:
    """A readable title from a file name: underscores become spaces, a stand-alone dash stays a
    separator (" - "), a dash inside a word becomes a space, and spaces are collapsed."""
    text = Path(path).stem.replace("_", " ")
    mark = "\x00"  # holds the separators while the in-word dashes become spaces
    text = _SEPARATOR.sub(f" {mark} ", text)
    text = re.sub(r"-+", " ", text).replace(mark, "-")
    return " ".join(text.split()).strip(" -–—")


def title_and_subject(path: Path, folder: Path) -> tuple[str, str | None]:
    title = filename_title(path)
    try:
        parts = Path(path).relative_to(folder).parts
    except ValueError:
        return title, None
    return title, (parts[0] if len(parts) > 1 else None)


def _empty() -> dict:
    return {"version": 1, "folders": [], "books": {}, "helper": {}}


def _record(book_id: str, sha: str | None, b: dict, folder: Path, status: str) -> dict:
    title, subject = title_and_subject(Path(b["path"]), folder)
    return {"id": book_id, "sha256": sha, "path": b["path"], "size": b["size"], "mtime": b["mtime"],
            "title": title, "subject": subject, "pages": None, "status": status,
            "text_quality": None, "chapters": [], "needs_parse": []}


def _path_id(path: str) -> str:
    return "path-" + hashlib.sha1(path.encode()).hexdigest()[:12]


_PLACEHOLDER, _ERROR, _TIMEOUT, _SKIP = (object() for _ in range(4))
# Only a hash failure is retried on rescan. access_denied is set by whoever was refused reading the
# book (often the overnight worker, whose permissions differ from Claude's); a rescan under Claude's
# permissions must not undo it, so only the worker's recheck clears it while the file is unchanged.
_RETRY = ("unreadable",)


def _by_path(books: dict) -> dict:
    return {r["path"]: r for r in books.values()}


def _unchanged(rec, b) -> bool:
    """Same path, size and mtime as a hashed, healthy record: nothing to do."""
    return (rec is not None and rec["sha256"] is not None and rec["size"] == b["size"]
            and rec["mtime"] == b["mtime"] and rec["status"] not in _RETRY)


def _hash_with_deadline(hasher, path: Path, budget: float):
    box: dict = {}

    def run():
        try:
            box["sha"] = hasher(path)
        except Exception:
            box["err"] = True

    t = threading.Thread(target=run, daemon=True, name="library-hash")
    t.start()
    t.join(budget)
    if t.is_alive():
        return _TIMEOUT
    return box["sha"] if "sha" in box else _ERROR



class Catalog:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.path = self.root / "library.json"

    def load(self) -> dict:
        try:
            state = json.loads(self.path.read_text("utf-8"))
        except (OSError, ValueError):
            return _empty()
        return {**_empty(), **state}

    def _write(self, state: dict) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(f"library.json.{os.getpid()}.{threading.get_ident()}.tmp")
        tmp.write_text(json.dumps(state, indent=1), "utf-8")
        os.replace(tmp, self.path)

    def save(self, state: dict) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        with FileLock(self.root / "library.lock"):
            self._write(state)

    @contextlib.contextmanager
    def update(self):
        """Load, let the caller mutate, and save, all under the library lock."""
        self.root.mkdir(parents=True, exist_ok=True)
        with FileLock(self.root / "library.lock"):
            state = self.load()
            yield state
            self._write(state)

    def rescan(self, folders, hasher=sha256_file, open_doc=None, stat=os.stat,
               on_drop: Callable[[str], None] | None = None, budget: float = 10.0,
               hash_budget: float = 120.0) -> dict:
        # open_doc is accepted for the later mapper; the catalog never opens a PDF.
        folders = [Path(f) for f in folders]
        found, unreach = discover(folders, budget=budget, stat=stat)
        out = {"new": [], "changed": [], "moved": [], "missing": [], "not_downloaded": [],
               "unreadable": [], "unreachable": [str(p) for p in unreach]}

        # Phase 1, outside the lock: hash what needs hashing (slow, may hang on Drive).
        hashes: dict[str, object] = {}
        before = self.load()
        by_path = _by_path(before["books"])
        dups = before.get("duplicates") or {}
        for b in found:
            if b["placeholder"]:
                continue
            rec = by_path.get(b["path"])
            if _unchanged(rec, b):
                continue
            dup = dups.get(b["path"])
            if rec is None and dup and dup[0] == b["size"] and dup[1] == b["mtime"] and dup[2]:
                hashes[b["path"]] = dup[2]  # an unchanged second copy: its hash is known
                continue
            try:
                if is_placeholder(stat(b["path"])):  # Drive took it offline meanwhile
                    hashes[b["path"]] = _PLACEHOLDER
                    continue
            except OSError:
                hashes[b["path"]] = _ERROR
                continue
            hashes[b["path"]] = _hash_with_deadline(hasher, Path(b["path"]), hash_budget)

        # Phase 2, under the lock: apply against freshly loaded state.
        with self.update() as state:
            state["folders"] = [str(f) for f in folders]
            self._apply(state, found, unreach, hashes, folders, on_drop, out)
        return out

    def _apply(self, state, found, unreach, hashes, folders, on_drop, out) -> None:
        books: dict = state["books"]
        found_paths = {b["path"] for b in found}
        old_dups = state.get("duplicates") or {}
        dups = {p: d for p, d in old_dups.items()  # copies we could not look at this time are kept
                if any(Path(p).is_relative_to(u) for u in unreach)}
        state["duplicates"] = dups
        seen: set[str] = set()  # keys of records whose file is present

        def folder_of(path: str) -> Path:
            return next((f for f in folders if Path(path).is_relative_to(f)), folders[0] if folders else Path("."))

        def drop(key: str) -> None:
            rec = books.pop(key)
            if on_drop:
                on_drop(rec["id"])
            shutil.rmtree(self.root / "books" / rec["id"], ignore_errors=True)

        def add_placeholder(b) -> None:
            pkey = f"path:{b['path']}"
            books[pkey] = _record(_path_id(b["path"]), None, b, folder_of(b["path"]), "not_downloaded")
            out["not_downloaded"].append(books[pkey]["id"])
            seen.add(pkey)

        for b in found:
            path = b["path"]
            key = next((k for k, r in books.items() if r["path"] == path), None)
            rec = books.get(key) if key else None
            sha = None
            if not b["placeholder"]:
                if _unchanged(rec, b):
                    seen.add(key)
                    rec["title"] = title_and_subject(Path(path), folder_of(path))[0]  # older versions' titles
                    if rec["status"] == "missing":
                        rec["status"] = "pending"
                    continue
                sha = hashes.get(path, _SKIP)
                if sha is _PLACEHOLDER:
                    b = {**b, "placeholder": True}
            if b["placeholder"]:
                if rec is None:
                    add_placeholder(b)
                else:  # a hashed record that went back online-only stays untouched
                    seen.add(key)
                    if rec["status"] == "not_downloaded":
                        out["not_downloaded"].append(rec["id"])
                continue
            if sha is _SKIP:
                if rec is not None:
                    seen.add(key)
                continue
            if sha is _TIMEOUT:
                out["unreachable"].append(path)
                if rec is not None:
                    seen.add(key)
                continue
            if sha is _ERROR:
                out["unreadable"].append(path)
                if rec is not None:
                    seen.add(key)
                    rec["status"] = "unreadable"
                continue
            if rec is not None and key.startswith("path:"):
                books.pop(key)  # downloaded: the hash-keyed record replaces the placeholder
                rec = None
            known = books.get(sha)
            if known is not None:
                seen.add(sha)
                if known["path"] == path:
                    known.update(size=b["size"], mtime=b["mtime"])
                elif known["path"] in found_paths:
                    dups[path] = [b["size"], b["mtime"], sha]  # remembered so it is not hashed again
                    continue  # a second copy of a book that is still in place
                else:
                    title, subject = title_and_subject(Path(path), folder_of(path))
                    known.update(path=path, size=b["size"], mtime=b["mtime"], title=title, subject=subject)
                    out["moved"].append(known["id"])
                if known["status"] in ("missing", "unreadable", "access_denied"):
                    known["status"] = "pending"
                continue
            if rec is not None:  # same path, new content
                drop(key)
                bucket = "changed"
            else:
                bucket = "new"
            books[sha] = _record(sha[:12], sha, b, folder_of(path), "pending")
            seen.add(sha)
            out[bucket].append(sha[:12])

        for key, rec in books.items():
            if key in seen or rec["status"] == "missing":
                continue
            if any(Path(rec["path"]).is_relative_to(u) for u in unreach):
                continue
            rec["status"] = "missing"
            out["missing"].append(rec["id"])
