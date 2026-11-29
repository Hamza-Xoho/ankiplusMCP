"""Tier 2: parse one chapter at a time, in queue order, under a per-chapter file lock.

Text-layer pages keep their tier-1 text when it passes the quality check
(`textclean.quality(text) == "good"`: at least 40 visible characters and few
single-letter tokens). Every other page of the chapter is OCRed. A chapter's
pages are written in one index transaction and only then is the chapter marked
`parsed` in library.json, so an interruption leaves it `mapped` and the next run
parses it again from the start. Server and helper share all of this through
files, so either may run it.
"""
from __future__ import annotations

import logging
import os
import time
from typing import Callable

from filelock import FileLock, Timeout

from . import messages
from .catalog import is_placeholder
from .textclean import quality, strip_page_number_lines

log = logging.getLogger(__name__)

OCR_DPI = 200
_KEEP = ("layer", "repaired")
RETRY_AFTER = 12 * 3600  # a failed chapter is tried again on a run at least this many seconds later


def have_ocr() -> bool:
    """Whether an OCR engine is installed (either OCRia-nano or Tesseract)."""
    from ..doctor import have
    try:
        return have("ocr")
    except Exception:
        return False


def _join_lines(words: list[dict]) -> str:
    """OCR word boxes to text: words grouped by line, lines top to bottom, words left to right."""
    lines: dict = {}
    for w in words:
        lines.setdefault(w.get("line_id"), []).append(w)
    ordered = sorted(lines.values(), key=lambda ws: (min(w["top"] for w in ws), min(w["left"] for w in ws)))
    return "\n".join(" ".join(w["text"] for w in sorted(ws, key=lambda w: w["left"])) for ws in ordered)


def default_ocr(page) -> str:
    """Rasterise a PyMuPDF page at 200 dpi and OCR it with the cards engine."""
    from PIL import Image
    from cards.extract.ocr import page_words
    pix = page.get_pixmap(dpi=OCR_DPI, alpha=False)
    image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    return _join_lines(page_words(image, min_conf=20, min_len=1))


def _find(state: dict, book_id: str):
    return next(((k, r) for k, r in state["books"].items() if r["id"] == book_id), (None, None))


def _chapter(rec: dict | None, n: int) -> dict | None:
    if rec is None:
        return None
    return next((c for c in rec.get("chapters", []) if c["n"] == n), None)


# A page slower than this is a stall (model load, a Drive read, a throttled process), not a rate.
MAX_SAMPLE_SECONDS = 30.0
_warm: set[int] = set()  # OCR engines that already loaded their model in this process


def _average(rates: dict, kind: str, seconds: float, pages: int) -> None:
    if pages <= 0:
        return
    done = rates.get(f"{kind}_pages", 0)
    rates[kind] = (rates.get(kind, 0.0) * done + seconds) / (done + pages)
    rates[f"{kind}_pages"] = done + pages


def parse_chapter(library, book_id: str, n: int, ocr: Callable = default_ocr,
                  cancel: Callable[[], bool] = lambda: False) -> bool:
    """Parse chapter `n` of `book_id`. True when it is parsed; False when locked, cancelled or failed."""
    return _parse(library, book_id, n, ocr, cancel) in ("parsed", "already")


def _parse(library, book_id: str, n: int, ocr, cancel) -> str:
    """'parsed', 'already', 'locked', 'cancelled', 'failed', 'denied' or 'gone'."""
    folder = library.root / "books" / book_id
    if not folder.is_dir():
        return "gone"
    lock = FileLock(folder / f".ch-{n}.lock")
    try:
        lock.acquire(timeout=0)
    except Timeout:
        return "locked"
    try:
        key, rec = _find(library.catalog.load(), book_id)  # re-read under the chapter lock
        ch = _chapter(rec, n)
        if ch is None or rec["status"] != "mapped":
            return "gone"
        if ch["state"] == "parsed":
            return "already"
        sha = rec["sha256"]
        try:
            outcome = _work(library, key, rec, ch, ocr, cancel)
        except Exception:
            log.warning("could not parse chapter %s of book %s", n, book_id, exc_info=True)
            _mark(library, key, sha, n, state="failed", reason=messages.chapter_failed(),
                  failed_at=time.time(), ocr_missing=not have_ocr())
            return "failed"
        return outcome
    finally:
        lock.release()


def _work(library, key: str, rec: dict, ch: dict, ocr, cancel) -> str:
    import pymupdf
    path = library.readable_path(rec)
    if path == rec["path"]:  # no copy of its own: read the book where it is
        try:
            st = os.stat(path)
        except PermissionError:
            return _denied(library, key, rec)
        except OSError:
            return "gone"  # moved or removed: the next refresh records that
        if is_placeholder(st):  # Drive took it back offline: never open it
            library._set(key, rec["sha256"], status="not_downloaded")
            return "gone"
    first, last = ch["pdf_start"], ch["pdf_end"]
    stored = {r["pdf_page"]: r for r in library.index.pages(rec["id"], first, last)}
    rows: list[tuple[int, str, str]] = []
    spent = {"layer": [0.0, 0], "ocr": [0.0, 0]}
    doc = None
    try:
        for p in range(first, last + 1):
            if cancel():
                return "cancelled"
            t0 = time.monotonic()
            row = stored.get(p)
            if row is not None and row["origin"] in _KEEP and quality(row["text"] or "") == "good":
                spent["layer"][0] += time.monotonic() - t0
                spent["layer"][1] += 1
                continue
            if doc is None:
                try:
                    if library._open is None:
                        with open(path, "rb"):  # a privacy refusal surfaces here as PermissionError
                            pass
                    doc = (library._open or pymupdf.open)(path)
                except PermissionError:
                    return _denied(library, key, rec)
            cold = ocr is default_ocr and id(ocr) not in _warm
            text = strip_page_number_lines((ocr(doc[p - 1]) or "").strip())
            _warm.add(id(ocr))
            rows.append((p, "ocr", text))
            took = time.monotonic() - t0
            if not cold and took <= MAX_SAMPLE_SECONDS:  # the first page also loads the model
                spent["ocr"][0] += took
                spent["ocr"][1] += 1
    finally:
        if doc is not None:
            doc.close()
    if rows:
        live = library.catalog.load()["books"].get(key)  # no lock: a cheap check, the update below decides
        if live is None or live["sha256"] != rec["sha256"]:
            return "gone"  # the book changed or went away meanwhile: write nothing for the old copy
        library.index.replace_pages(rec["id"], rows)
    done = {p for p, _, _ in rows}
    with library.catalog.update() as state:  # last step: until here the chapter stays 'mapped'
        live = state["books"].get(key)
        if live is None or live["sha256"] != rec["sha256"]:
            return "gone"  # remapped meanwhile; the new record starts over
        c = _chapter(live, ch["n"])
        if c is None:
            return "gone"
        c["state"] = "parsed"
        for stale in ("reason", "failed_at", "ocr_missing"):
            c.pop(stale, None)
        live["needs_parse"] = [p for p in live.get("needs_parse", []) if p not in done]
        state["wanted"] = [w for w in state.get("wanted", []) if list(w) != [rec["id"], ch["n"]]]
        rates = state.setdefault("rates", {})
        for kind, (seconds, pages) in spent.items():
            _average(rates, kind, seconds, pages)
    return "parsed"


def _denied(library, key: str, rec: dict) -> str:
    """macOS privacy (TCC) refused reading the book: the student must allow access."""
    log.warning("access denied reading book %s", rec["id"])
    library._set(key, rec["sha256"], status="access_denied")
    return "denied"


def _mark(library, key: str, sha: str, n: int, **fields) -> None:
    with library.catalog.update() as state:
        live = state["books"].get(key)
        if live is None or live["sha256"] != sha:
            return
        c = _chapter(live, n)
        if c is not None:
            c.update(fields)
        state["wanted"] = [w for w in state.get("wanted", []) if list(w) != [live["id"], n]]


def retry_due(c: dict, now: float, ocr_ok: bool) -> bool:
    """A failed chapter is tried again 12 hours later, or at once when it failed for want of an OCR engine
    that is installed now."""
    if c.get("state") != "failed":
        return False
    if c.get("ocr_missing") and ocr_ok:
        return True
    return now - float(c.get("failed_at") or 0) >= RETRY_AFTER


def _open_chapters(rec: dict, now: float, ocr_ok: bool) -> list[int]:
    return [c["n"] for c in rec.get("chapters", [])
            if c["state"] == "mapped" or retry_due(c, now, ocr_ok)]


def queue(state: dict, settings, wanted, now: float | None = None, ocr_ok: bool = False) -> list[tuple[str, int]]:
    """Unparsed chapters of mapped books (failed ones only when a retry is due): wanted, then current
    subjects, then smallest books first."""
    now = time.time() if now is None else now
    books = [r for r in state.get("books", {}).values() if r.get("status") == "mapped"]
    by_id = {r["id"]: r for r in books}
    out: list[tuple[str, int]] = []
    seen: set[tuple[str, int]] = set()

    def add(item: tuple[str, int]) -> None:
        if item not in seen:
            seen.add(item)
            out.append(item)

    for w in wanted or []:
        bid, n = w[0], int(w[1])
        if bid in by_id and n in _open_chapters(by_id[bid], now, ocr_ok):
            add((bid, n))

    def size(r: dict):
        return (r.get("pages") or 0, (r.get("title") or "").casefold(), r["id"])

    subjects = [s.casefold() for s in (getattr(settings, "current_subjects", None) or ())]
    ranked = sorted(books, key=size)
    for s in subjects:
        for r in ranked:
            if (r.get("subject") or "").casefold() == s:
                for n in _open_chapters(r, now, ocr_ok):
                    add((r["id"], n))
    for r in ranked:
        for n in _open_chapters(r, now, ocr_ok):
            add((r["id"], n))
    return out
