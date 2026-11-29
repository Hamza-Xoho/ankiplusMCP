"""The book catalog: discovery, Drive placeholders, hashing and rescans.

Books are read-only. A Google Drive placeholder (SF_DATALESS) is never hashed
or opened, because that would trigger a download.
"""
from __future__ import annotations

import hashlib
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


def title_and_subject(path: Path, folder: Path) -> tuple[str, str | None]:
    title = re.sub(r"[_\-]+", " ", Path(path).stem).strip()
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

    def save(self, state: dict) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        with FileLock(self.root / "library.lock"):
            tmp = self.path.with_name(f"library.json.{os.getpid()}.{threading.get_ident()}.tmp")
            tmp.write_text(json.dumps(state, indent=1), "utf-8")
            os.replace(tmp, self.path)

    def rescan(self, folders, hasher=sha256_file, open_doc=None, stat=os.stat,
               on_drop: Callable[[str], None] | None = None, budget: float = 10.0) -> dict:
        # open_doc is accepted for the later mapper; the catalog never opens a PDF.
        folders = [Path(f) for f in folders]
        state = self.load()
        state["folders"] = [str(f) for f in folders]
        books: dict = state["books"]
        found, unreach = discover(folders, budget=budget, stat=stat)
        out = {"new": [], "changed": [], "moved": [], "missing": [], "not_downloaded": [],
               "unreachable": [str(p) for p in unreach]}
        found_paths = {b["path"] for b in found}
        seen: set[str] = set()  # keys of records whose file is present

        def folder_of(path: str) -> Path:
            return next((f for f in folders if Path(path).is_relative_to(f)), folders[0] if folders else Path("."))

        def drop(key: str) -> None:
            rec = books.pop(key)
            if on_drop:
                on_drop(rec["id"])
            shutil.rmtree(self.root / "books" / rec["id"], ignore_errors=True)

        for b in found:
            path = b["path"]
            key = next((k for k, r in books.items() if r["path"] == path), None)
            rec = books.get(key) if key else None
            if b["placeholder"]:
                if rec is None:
                    pkey = f"path:{path}"
                    books[pkey] = _record(_path_id(path), None, b, folder_of(path), "not_downloaded")
                    out["not_downloaded"].append(books[pkey]["id"])
                    seen.add(pkey)
                else:
                    seen.add(key)
                    if rec["status"] == "not_downloaded":
                        out["not_downloaded"].append(rec["id"])
                continue
            if (rec is not None and not key.startswith("path:") and rec["size"] == b["size"]
                    and rec["mtime"] == b["mtime"]):
                seen.add(key)
                if rec["status"] == "missing":
                    rec["status"] = "pending"
                continue
            try:
                sha = hasher(Path(path))
            except OSError:
                if rec is not None:
                    seen.add(key)
                    rec["status"] = "unreadable"
                continue
            if rec is not None and key.startswith("path:"):
                books.pop(key)  # downloaded: the hash-keyed record replaces the placeholder
                rec = None
            known = books.get(sha)
            if known is not None:
                if known["path"] == path:
                    known.update(size=b["size"], mtime=b["mtime"])
                    seen.add(sha)
                    if known["status"] == "missing":
                        known["status"] = "pending"
                elif known["path"] in found_paths:
                    seen.add(sha)  # a second copy of a book that is still in place
                else:
                    known.update(path=path, size=b["size"], mtime=b["mtime"])
                    title, subject = title_and_subject(Path(path), folder_of(path))
                    known.update(title=title, subject=subject)
                    if known["status"] == "missing":
                        known["status"] = "pending"
                    seen.add(sha)
                    out["moved"].append(known["id"])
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
        self.save(state)
        return out
