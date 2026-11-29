"""Tier-2 per-chapter parse, queue order and on-demand parsing."""
from __future__ import annotations

import pytest
from filelock import FileLock

from ankiplusmcp.library import messages
import time

from ankiplusmcp.library import parse as parse_mod
from ankiplusmcp.library.parse import parse_chapter, queue
from ankiplusmcp.settings import LibrarySettings



BLANKS = {2: "", 3: ""}  # pages 2 and 3 have no text layer


@pytest.fixture
def blank_lib(tmp_path, make_book):
    """A library with one book: chapter 1 = pages 1-4 (2 and 3 blank), chapter 2 = pages 5-8."""
    from ankiplusmcp.library import Library
    books = tmp_path / "Books"
    (books / "Anatomy").mkdir(parents=True)
    make_book(pages=8, toc=[[1, "Pharynx", 1], [1, "Larynx", 5]], body=BLANKS,
              path=books / "Anatomy" / "Scanned_Notes.pdf")
    library = Library(tmp_path / "library", [books], tmp_path / "config" / "library-settings.json")
    library.refresh(force=True, wait=None)
    (rec,) = library.catalog.load()["books"].values()
    return library, rec["id"]


def _chapter(library, bid, n):
    rec = next(r for r in library.catalog.load()["books"].values() if r["id"] == bid)
    return next(c for c in rec["chapters"] if c["n"] == n)


def test_chapter_parse_ocrs_only_pages_without_text(blank_lib):
    lib, bid = blank_lib
    calls = []
    ok = parse_chapter(lib, bid, 1, ocr=lambda p: calls.append(p.number) or "Constrictor muscles of the wall")
    assert ok and calls == [1, 2]  # 0-based page numbers of PDF pages 2 and 3
    assert lib.search("constrictor", None, 0, 5)["total"] == 2
    assert _chapter(lib, bid, 1)["state"] == "parsed"
    assert _chapter(lib, bid, 2)["state"] == "mapped"
    rec = lib.resolve_book(bid)
    assert rec["needs_parse"] == []
    rates = lib.catalog.load()["rates"]
    assert rates["layer"] >= 0 and rates["ocr"] >= 0
    pages = {r["pdf_page"]: r["origin"] for r in lib.index.pages(bid, 1, 4)}
    assert pages == {1: "layer", 2: "ocr", 3: "ocr", 4: "layer"}


def test_chapter_parse_keeps_good_layer_without_ocr(blank_lib):
    lib, bid = blank_lib
    calls = []
    assert parse_chapter(lib, bid, 2, ocr=lambda p: calls.append(p.number) or "x")
    assert calls == []
    assert _chapter(lib, bid, 2)["state"] == "parsed"


def test_chapter_lock_excludes_second_parser(blank_lib):
    lib, bid = blank_lib
    with FileLock(lib.root / "books" / bid / ".ch-1.lock"):
        assert parse_chapter(lib, bid, 1, ocr=lambda p: "never") is False
    assert _chapter(lib, bid, 1)["state"] == "mapped"


def test_failure_marks_chapter_failed_with_plain_reason(blank_lib):
    lib, bid = blank_lib

    def boom(page):
        raise RuntimeError("tesseract exploded at 0xdeadbeef")

    assert parse_chapter(lib, bid, 1, ocr=boom) is False
    ch = _chapter(lib, bid, 1)
    assert ch["state"] == "failed"
    assert ch["reason"].endswith(".") and "0x" not in ch["reason"] and "tesseract" not in ch["reason"]
    assert (bid, 1) not in queue(lib.catalog.load(), None, [])


def test_cancel_leaves_chapter_mapped(blank_lib):
    lib, bid = blank_lib
    assert parse_chapter(lib, bid, 1, ocr=lambda p: "text", cancel=lambda: True) is False
    assert _chapter(lib, bid, 1)["state"] == "mapped"


def test_interrupted_chapter_resumes(blank_lib):
    lib, bid = blank_lib
    seen = []

    def flaky(page):
        seen.append(page.number)
        if len(seen) == 2:
            raise KeyboardInterrupt
        return "Recovered constrictor text"

    lib.ocr = flaky
    with pytest.raises(KeyboardInterrupt):
        lib.parse_next(lambda: False)
    assert _chapter(lib, bid, 1)["state"] == "mapped"
    assert lib.index.pages(bid, 2, 2)[0]["origin"] == "none"  # nothing half-written
    lib.ocr = lambda p: "Recovered constrictor text"
    assert lib.parse_next(lambda: False) == (bid, 1)
    assert _chapter(lib, bid, 1)["state"] == "parsed"
    assert lib.parse_next(lambda: False) == (bid, 2)
    assert lib.parse_next(lambda: False) is None


def test_parse_next_skips_chapter_locked_elsewhere(blank_lib):
    lib, bid = blank_lib
    lib.ocr = lambda p: "text from ocr"
    with FileLock(lib.root / "books" / bid / ".ch-1.lock"):
        assert lib.parse_next(lambda: False) == (bid, 2)
    assert _chapter(lib, bid, 1)["state"] == "mapped"


def _book(bid, subject, pages, states, status="mapped"):
    return {"id": bid, "sha256": bid * 4, "title": bid, "subject": subject, "pages": pages, "status": status,
            "chapters": [{"n": i + 1, "title": f"c{i + 1}", "pdf_start": 1, "pdf_end": 1, "state": s}
                         for i, s in enumerate(states)]}


def test_queue_order_wanted_then_current_subjects_then_small_books():
    books = [
        _book("big", "Pathology", 900, ["mapped", "mapped"]),
        _book("small", "Pathology", 50, ["mapped", "parsed", "failed"]),
        _book("phys", "Physiology", 400, ["mapped"]),
        _book("anat", "Anatomy", 300, ["parsed", "mapped"]),
        _book("anat2", "Anatomy", 100, ["mapped"]),
        _book("gone", "Anatomy", 10, ["mapped"], status="missing"),
    ]
    books[1]["chapters"][2]["failed_at"] = time.time()  # failed just now: not retried yet
    state = {"books": {b["sha256"]: b for b in books}}
    settings = LibrarySettings(current_subjects=("Physiology", "anatomy"))
    wanted = [("big", 2), ("small", 2), ("gone", 1), ("big", 2), ("nope", 1)]
    assert queue(state, settings, wanted) == [
        ("big", 2),                              # wanted first (parsed/missing/unknown ones dropped)
        ("phys", 1),                             # then current subjects, in their order
        ("anat2", 1), ("anat", 2),               # same subject: smaller book first
        ("small", 1), ("big", 1),                # then the rest by page count, largest last
    ]
    assert queue(state, None, []) == [("small", 1), ("anat2", 1), ("anat", 2), ("phys", 1), ("big", 1), ("big", 2)]


def test_want_persists_in_library_json(blank_lib):
    lib, bid = blank_lib
    lib.want(bid, [2, 1])
    lib.want(bid, [2])
    assert lib.catalog.load()["wanted"] == [[bid, 2], [bid, 1]]
    lib.ocr = lambda p: "ocr text"
    assert lib.parse_next(lambda: False) == (bid, 2)  # wanted order beats book order
    assert lib.catalog.load()["wanted"] == [[bid, 1]]


def test_read_section_with_missing_pages_starts_on_demand_parse(blank_lib):
    lib, bid = blank_lib
    lib.ocr = lambda p: "Constrictor muscles from the scan"
    first = lib.read(bid, pages="pdf:1-4")
    assert first["missing_pages"] == [2, 3]
    assert first["parsing"] is True
    assert first["message"] == messages.parsing_now("Scanned Notes", 2, 3)
    assert "[pdf p. 1]" in first["text"]
    lib._ondemand.join(30)
    assert not lib._ondemand.is_alive()
    second = lib.read(bid, pages="pdf:1-4")
    assert second["missing_pages"] == [] and second["parsing"] is False and "message" not in second
    assert "Constrictor muscles from the scan" in second["text"]
    assert lib.status()["books"][0]["chapters_parsed"] == 1


def test_read_does_not_reparse_failed_chapter(blank_lib):
    lib, bid = blank_lib
    parse_chapter(lib, bid, 1, ocr=lambda p: (_ for _ in ()).throw(RuntimeError("x")))
    out = lib.read(bid, pages="pdf:1-4")
    assert out["parsing"] is False and out["message"] == messages.pages_without_text()


def test_parsing_now_wording():
    assert messages.parsing_now("Gray's", 1040, 1052) == (
        "I'm reading pages 1040–1052 of Gray's now. Ask me again in a minute or two.")
    assert messages.parsing_now("Gray's", 7, 7) == "I'm reading page 7 of Gray's now. Ask me again in a minute or two."


def test_missing_file_is_not_marked_failed(blank_lib):
    lib, bid = blank_lib
    import os
    os.remove(lib.resolve_book(bid)["path"])
    assert parse_chapter(lib, bid, 1, ocr=lambda p: "x") is False
    assert _chapter(lib, bid, 1)["state"] == "mapped"


def test_ocr_words_join_into_lines_in_reading_order():
    from ankiplusmcp.library.parse import _join_lines
    words = [{"text": "wall", "left": 60, "top": 52, "line_id": (1, 1, 2)},
             {"text": "The", "left": 10, "top": 10, "line_id": (1, 1, 1)},
             {"text": "pharyngeal", "left": 10, "top": 50, "line_id": (1, 1, 2)},
             {"text": "pharynx", "left": 50, "top": 11, "line_id": (1, 1, 1)}]
    assert _join_lines(words) == "The pharynx\npharyngeal wall"


def test_permission_error_writing_the_index_is_not_access_denied(blank_lib, monkeypatch):
    lib, bid = blank_lib

    def refused(*a, **kw):
        raise PermissionError(13, "Permission denied", "index.sqlite")
    monkeypatch.setattr(lib.index, "replace_pages", refused)
    assert not parse_chapter(lib, bid, 1, ocr=lambda p: "text")
    assert lib.resolve_book(bid)["status"] == "mapped"
    assert _chapter(lib, bid, 1)["state"] == "failed"


def _boom(page):
    raise RuntimeError("engine failed")


def _fail_at(lib, bid, n, seconds_ago, **extra):
    with lib.catalog.update() as state:
        rec = next(r for r in state["books"].values() if r["id"] == bid)
        c = next(c for c in rec["chapters"] if c["n"] == n)
        c.update(state="failed", reason=messages.chapter_failed(), failed_at=time.time() - seconds_ago, **extra)


def test_failed_chapter_records_when_and_is_retried_after_twelve_hours(blank_lib, monkeypatch):
    lib, bid = blank_lib
    monkeypatch.setattr(parse_mod, "have_ocr", lambda: True)
    before = time.time()
    assert parse_chapter(lib, bid, 1, ocr=_boom) is False
    ch = _chapter(lib, bid, 1)
    assert ch["state"] == "failed" and ch["failed_at"] >= before and not ch.get("ocr_missing")
    assert (bid, 1) not in queue(lib.catalog.load(), None, [])  # just failed: not yet
    _fail_at(lib, bid, 1, 13 * 3600)
    assert (bid, 1) in queue(lib.catalog.load(), None, [])
    lib.ocr = lambda page: "Constrictor muscles of the wall"
    assert lib.parse_next() == (bid, 1)  # retried, and this time it works
    ch = _chapter(lib, bid, 1)
    assert ch["state"] == "parsed" and "reason" not in ch and "failed_at" not in ch


def test_chapter_failed_for_missing_ocr_is_retried_once_the_engine_is_there(blank_lib, monkeypatch):
    lib, bid = blank_lib
    monkeypatch.setattr(parse_mod, "have_ocr", lambda: False)
    assert parse_chapter(lib, bid, 1, ocr=_boom) is False
    assert _chapter(lib, bid, 1)["ocr_missing"] is True
    state = lib.catalog.load()
    assert (bid, 1) not in queue(state, None, [], ocr_ok=False)
    assert (bid, 1) in queue(state, None, [], ocr_ok=True)


def test_status_stops_promising_failed_chapters_and_says_so(blank_lib, monkeypatch):
    lib, bid = blank_lib
    lib.save_settings(study_mode="books")
    with lib.catalog.update() as state:
        state["helper"] = {"installed": True}
        rec = next(r for r in state["books"].values() if r["id"] == bid)
        rec["text_quality"] = "partial"
        rec["chapters"][1]["state"] = "parsed"
    _fail_at(lib, bid, 1, 60)
    title = lib.resolve_book(bid)["title"]
    monkeypatch.setattr(parse_mod, "have_ocr", lambda: True)
    st = lib.status()
    assert st["message"] == messages.ready(1)  # no "tonight", no "full text when you need it"
    assert st["estimate"] is None
    assert messages.chapters_unreadable(title) in st["needs_you"]
    assert st["books"][0]["chapters_failed"] == 1
    _fail_at(lib, bid, 1, 60, ocr_missing=True)
    monkeypatch.setattr(parse_mod, "have_ocr", lambda: False)
    needs = lib.status()["needs_you"]
    assert messages.ocr_missing(title) in needs and messages.chapters_unreadable(title) not in needs
    for sentence in (messages.ocr_missing(title), messages.chapters_unreadable(title), messages.chapter_failed()):
        assert "/" not in sentence and "`" not in sentence and sentence.endswith(".")


def test_book_dropped_during_parse_leaves_no_index_rows(blank_lib):
    lib, bid = blank_lib

    def ocr_while_book_is_replaced(page):
        with lib.catalog.update() as state:  # the file changed: a rescan dropped the old record
            for key in [k for k, r in state["books"].items() if r["id"] == bid]:
                state["books"].pop(key)
        lib.index.drop_book(bid)
        return "Constrictor muscles of the wall"

    assert parse_chapter(lib, bid, 1, ocr=ocr_while_book_is_replaced) is False
    assert bid not in lib.index.books()


def test_refresh_drops_index_rows_of_books_no_longer_in_the_library(blank_lib):
    lib, bid = blank_lib
    lib.index.replace_pages("orphan123456", [(1, "ocr", "Constrictor muscles of an old copy")])
    assert lib.index.books() == {bid, "orphan123456"}
    lib.refresh(force=True, wait=None)
    assert lib.index.books() == {bid}
    assert lib.search("constrictor", None, 0, 5)["total"] == 0


def test_parse_records_rates_that_the_estimate_reads(blank_lib, monkeypatch):
    import ankiplusmcp.library.library as library_mod
    lib, bid = blank_lib

    def slow_ocr(page):
        time.sleep(0.02)
        return "Constrictor muscles of the wall"
    assert parse_chapter(lib, bid, 1, ocr=slow_ocr)
    state = lib.catalog.load()
    rates = state["rates"]
    assert rates["ocr"] >= 0.02 and rates["ocr_pages"] == 2 and rates["layer_pages"] == 2 and "layer" in rates
    seen = []
    monkeypatch.setattr(library_mod.messages, "reading_estimate", lambda s: seen.append(s) or "x")
    with lib.catalog.update() as st:  # chapter 2 (pages 5-8): two scanned pages, two text pages
        rec = next(r for r in st["books"].values() if r["id"] == bid)
        rec["needs_parse"] = [5, 6]
    state = lib.catalog.load()
    mapped = [r for r in state["books"].values() if r["status"] == "mapped"]
    assert lib._estimate(state, mapped) == "x"
    assert seen[-1] == pytest.approx(2 * rates["ocr"] + 2 * rates["layer"])


def test_estimate_uses_a_measured_zero_rate(blank_lib, monkeypatch):
    import ankiplusmcp.library.library as library_mod
    lib, bid = blank_lib
    seen = []
    monkeypatch.setattr(library_mod.messages, "reading_estimate", lambda s: seen.append(s) or "x")
    with lib.catalog.update() as st:
        st["rates"] = {"layer": 0.0, "layer_pages": 8, "ocr": 1.0, "ocr_pages": 2}
    state = lib.catalog.load()
    mapped = [r for r in state["books"].values() if r["status"] == "mapped"]
    lib._estimate(state, mapped)
    assert seen[-1] == pytest.approx(2 * 1.0)  # pages 2-3 need OCR; text pages cost what was measured: 0


def test_stalled_and_model_loading_ocr_pages_are_not_timed(blank_lib, monkeypatch):
    import ankiplusmcp.library.parse as parse_mod
    lib, bid = blank_lib
    clock = iter(range(0, 10_000, 100))  # every page appears to take 100 s
    monkeypatch.setattr(parse_mod.time, "monotonic", lambda: next(clock))
    assert parse_chapter(lib, bid, 1, ocr=lambda page: "Constrictor muscles of the wall")
    rates = lib.catalog.load()["rates"]
    assert rates.get("ocr_pages", 0) == 0  # pages were parsed but no stalled rate was stored



def test_the_model_loading_first_ocr_page_is_not_timed(blank_lib, monkeypatch):
    import ankiplusmcp.library.parse as parse_mod
    lib, bid = blank_lib
    calls = []

    def fake_default(page):
        calls.append(1)
        return "Constrictor muscles of the wall"
    monkeypatch.setattr(parse_mod, "_warm", set())
    monkeypatch.setattr(parse_mod, "default_ocr", fake_default)
    assert parse_chapter(lib, bid, 1, ocr=fake_default)
    rates = lib.catalog.load()["rates"]
    assert len(calls) == 2 and rates["ocr_pages"] == 1  # page 2 loaded the model; only page 3 is timed


def test_an_older_map_is_remapped_keeping_ocr_pages_and_parsed_chapters(blank_lib):
    from ankiplusmcp.library import library as library_mod
    lib, bid = blank_lib
    assert parse_chapter(lib, bid, 1, ocr=lambda p: "Constrictor muscles of the wall")
    with lib.catalog.update() as st:
        rec = next(r for r in st["books"].values() if r["id"] == bid)
        assert rec["map_version"] == library_mod.MAP_VERSION
        rec["map_version"] = library_mod.MAP_VERSION - 1
    out = lib.refresh(force=True, wait=None)
    assert bid in out["mapped"]
    rec = next(r for r in lib.catalog.load()["books"].values() if r["id"] == bid)
    assert rec["map_version"] == library_mod.MAP_VERSION and rec["needs_parse"] == []
    assert _chapter(lib, bid, 1)["state"] == "parsed" and _chapter(lib, bid, 2)["state"] == "mapped"
    assert lib.search("constrictor", None, 0, 5)["total"] == 2
    assert lib.refresh(force=True, wait=None)["mapped"] == []  # current maps are left alone


def _cloud_lib(tmp_path, make_book, cloud=True):
    from ankiplusmcp.library import Library
    books = tmp_path / "Books"
    (books / "Anatomy").mkdir(parents=True)
    src = books / "Anatomy" / "Scanned_Notes.pdf"
    make_book(pages=8, toc=[[1, "Pharynx", 1], [1, "Larynx", 5]], body=BLANKS, path=src)
    lib = Library(tmp_path / "library", [books], tmp_path / "config" / "library-settings.json")
    lib._cloud = lambda path: cloud
    lib.refresh(force=True, wait=None)
    (rec,) = lib.catalog.load()["books"].values()
    return lib, rec, src


def test_cloud_synced_books_are_copied_and_read_from_the_copy(tmp_path, make_book, monkeypatch):
    import ankiplusmcp.library.parse as parse_mod
    lib, rec, src = _cloud_lib(tmp_path, make_book)
    copy = lib.root / "books" / rec["id"] / "book.pdf"
    assert copy.read_bytes() == src.read_bytes() and lib.readable_path(rec) == str(copy)
    # Drive evicts the original to an online-only placeholder: parsing still works from the copy
    monkeypatch.setattr(parse_mod, "is_placeholder", lambda st: True)
    assert parse_chapter(lib, rec["id"], 1, ocr=lambda p: "Constrictor muscles of the wall")
    assert lib.search("constrictor", None, 0, 5)["total"] == 2


def test_local_books_are_not_copied(tmp_path, make_book):
    lib, rec, src = _cloud_lib(tmp_path, make_book, cloud=False)
    assert not (lib.root / "books" / rec["id"] / "book.pdf").exists() and lib.readable_path(rec) == str(src)


def test_a_changed_book_gets_a_new_copy_and_the_old_one_goes(tmp_path, make_book):
    lib, rec, src = _cloud_lib(tmp_path, make_book)
    make_book(pages=9, toc=[[1, "Pharynx", 1]], path=src)
    lib.refresh(force=True, wait=None)
    (new,) = lib.catalog.load()["books"].values()
    assert new["id"] != rec["id"] and not (lib.root / "books" / rec["id"]).exists()
    assert (lib.root / "books" / new["id"] / "book.pdf").read_bytes() == src.read_bytes()


def test_cloud_paths_are_recognised(tmp_path, monkeypatch):
    from ankiplusmcp.library.library import is_cloud_synced
    monkeypatch.setenv("HOME", str(tmp_path))
    assert is_cloud_synced(str(tmp_path / "Library/CloudStorage/GoogleDrive-x/My Drive/Books/a.pdf"))
    assert is_cloud_synced(str(tmp_path / "Library/Mobile Documents/com~apple~CloudDocs/a.pdf"))
    assert is_cloud_synced("/Volumes/GoogleDrive/My Drive/a.pdf")
    assert not is_cloud_synced(str(tmp_path / "Documents/Books/a.pdf"))


def test_no_copy_when_the_disk_is_nearly_full(tmp_path, make_book, monkeypatch):
    import ankiplusmcp.library.library as library_mod
    monkeypatch.setattr(library_mod, "COPY_KEEP_FREE", 1 << 60)
    lib, rec, src = _cloud_lib(tmp_path, make_book)
    assert rec["status"] == "mapped" and lib.readable_path(rec) == str(src)
