"""SQLite FTS5 index over headings, figure captions and page text.

One connection per call, so server threads and the background worker process
can share the file (WAL, 30 second busy timeout, short transactions).
"""
from __future__ import annotations

import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

_SCHEMA = """
CREATE TABLE IF NOT EXISTS pages(
  book TEXT, pdf_page INT, origin TEXT, text TEXT, PRIMARY KEY(book, pdf_page));
CREATE VIRTUAL TABLE IF NOT EXISTS fts USING fts5(
  text, kind UNINDEXED, book UNINDEXED, ref UNINDEXED, pdf_page UNINDEXED,
  tokenize='unicode61 remove_diacritics 2');
"""
_CAP = 1000
_CHUNK = 500


def _match(query: str) -> str:
    words = [w.replace('"', "") for w in query.split()]
    return " ".join(f'"{w}"' for w in words if w.strip())


class Index:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db:
            db.executescript(_SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        db.execute("PRAGMA busy_timeout=30000")
        db.execute("PRAGMA journal_mode=WAL")
        return db

    @contextmanager
    def _tx(self):
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                yield db
            except BaseException:
                db.execute("ROLLBACK")
                raise
            db.execute("COMMIT")

    @staticmethod
    def _delete_fts(db, book: str, kind: str, pages: list[int] | None = None) -> None:
        if pages is None:
            db.execute("DELETE FROM fts WHERE kind=? AND book=?", (kind, book))
            return
        for i in range(0, len(pages), _CHUNK):
            part = pages[i:i + _CHUNK]
            marks = ",".join("?" * len(part))
            db.execute(
                "DELETE FROM fts WHERE rowid IN (SELECT rowid FROM fts WHERE kind=? AND book=? "
                f"AND pdf_page IN ({marks}))", (kind, book, *part))

    def replace_pages(self, book: str, rows: list[tuple[int, str, str]]) -> None:
        with self._tx() as db:
            self._delete_fts(db, book, "page", [r[0] for r in rows])
            db.executemany("INSERT OR REPLACE INTO pages VALUES(?,?,?,?)",
                           [(book, p, o, t) for p, o, t in rows])
            db.executemany(
                "INSERT INTO fts(text,kind,book,ref,pdf_page) VALUES(?,?,?,?,?)",
                [(t, "page", book, str(p), p) for p, _o, t in rows])

    def replace_map(self, book: str, headings: list[dict], captions: list[dict]) -> None:
        with self._tx() as db:
            self._delete_fts(db, book, "heading")
            self._delete_fts(db, book, "caption")
            db.executemany(
                "INSERT INTO fts(text,kind,book,ref,pdf_page) VALUES(?,?,?,?,?)",
                [(h["title"], "heading", book, h["id"], h["pdf_page"]) for h in headings])
            db.executemany(
                "INSERT INTO fts(text,kind,book,ref,pdf_page) VALUES(?,?,?,?,?)",
                [(f'{c["label"]} {c.get("text", "")}'.strip(), "caption", book, c["label"], c["pdf_page"])
                 for c in captions])

    def drop_book(self, book: str) -> None:
        with self._tx() as db:
            db.execute("DELETE FROM fts WHERE book=?", (book,))
            db.execute("DELETE FROM pages WHERE book=?", (book,))

    def books(self) -> set[str]:
        """Every book id that has rows in the index."""
        with closing(self._connect()) as db:
            cur = db.execute("SELECT book FROM pages UNION SELECT DISTINCT book FROM fts")
            return {b for (b,) in cur}

    def pages(self, book: str, first: int, last: int) -> list[dict]:
        with closing(self._connect()) as db:
            cur = db.execute(
                "SELECT pdf_page, origin, text FROM pages WHERE book=? AND pdf_page BETWEEN ? AND ? "
                "ORDER BY pdf_page", (book, first, last))
            return [{"pdf_page": p, "origin": o, "text": t} for p, o, t in cur]

    def search(self, query: str, book: str | None, offset: int, limit: int):
        expr = _match(query)
        if not expr:
            return [], 0
        where = "fts MATCH ?" + (" AND book=?" if book else "")
        args = [expr] + ([book] if book else [])
        with closing(self._connect()) as db:
            total = db.execute(
                f"SELECT count(*) FROM (SELECT 1 FROM fts WHERE {where} LIMIT {_CAP})", args).fetchone()[0]
            cur = db.execute(
                "SELECT kind, book, ref, pdf_page, snippet(fts,0,'**','**','…',12) FROM fts "
                f"WHERE {where} ORDER BY CASE kind WHEN 'heading' THEN 0 WHEN 'caption' THEN 1 ELSE 2 END, "
                "bm25(fts) LIMIT ? OFFSET ?", [*args, limit, offset])
            hits = [{"kind": k, "book": b, "ref": r, "pdf_page": int(p), "snippet": s}
                    for k, b, r, p, s in cur]
        return hits, total
