import asyncio
import json
import re

import pytest

from ankiplusmcp import settings
from ankiplusmcp.library import Library, messages
from ankiplusmcp.store import DomainError

_INTERNAL = re.compile(r"[0-9a-f]{12}|/|\\|[A-Z]{3,}_?[A-Z]*:")


def _gray(lib):
    return lib.resolve_book("gray")["id"]


def test_refresh_maps_and_search_finds_section(lib):
    st = lib.status()
    assert st["books"][0]["status"] == "mapped" and st["setup_needed"] is True
    assert {b["status"] for b in st["books"]} == {"mapped"}
    assert {b["subject"] for b in st["books"]} == {"Anatomy", "Physiology"}
    hits = lib.search("pharynx", None, 0, 20)["hits"]
    assert hits[0]["kind"] == "heading" and hits[0]["section_path"].endswith("Pharynx")
    assert hits[0]["printed"] == hits[0]["pdf_page"] - 28
    assert hits[0]["section_path"] == "Head and Neck › Pharynx"
    assert hits[0]["title"] == "Grays Anatomy for Students"
    assert re.fullmatch(r"[0-9a-f]{12}", hits[0]["book"])


def test_refresh_writes_map_and_book_record(lib):
    gid = _gray(lib)
    rec = lib.catalog.load()["books"]
    rec = next(r for r in rec.values() if r["id"] == gid)
    assert rec["pages"] == 60 and rec["text_quality"] == "good"
    assert rec["chapters"][0]["title"] == "Front matter"
    assert {c["state"] for c in rec["chapters"]} == {"mapped"}
    m = json.loads((lib.root / "books" / gid / "map.json").read_text())
    assert set(m) == {"headings", "page_map", "captions"}
    guyton = lib.resolve_book("guyton")
    assert guyton["needs_parse"] == [3]


def test_map_whole_book_and_subtree(lib):
    m = lib.map("gray", None, 1, 0, 100)
    assert [h["title"] for h in m["headings"]] == ["Head and Neck", "Thorax"]
    m = lib.map("gray", None, 2, 0, 100)
    assert m["total"] == 5 and m["next_offset"] is None
    pharynx = next(h for h in m["headings"] if h["title"] == "Pharynx")
    assert pharynx == {"id": pharynx["id"], "level": 2, "title": "Pharynx", "pdf_page": 40,
                       "printed": 12, "parsed": False}
    head = m["headings"][0]
    sub = lib.map("gray", head["id"], 1, 0, 100)
    assert [h["title"] for h in sub["headings"]] == ["Head and Neck", "Larynx", "Pharynx", "Oesophagus"]
    page = lib.map("gray", None, 2, 1, 2)
    assert [h["title"] for h in page["headings"]] == ["Larynx", "Pharynx"] and page["next_offset"] == 3
    with pytest.raises(DomainError) as e:
        lib.map("gray", "h99", 2, 0, 100)
    assert e.value.code == "SECTION"


def test_read_section_trims_to_heading_and_marks_printed_pages(lib):
    pharynx = next(h for h in lib.map("gray", None, 2, 0, 100)["headings"] if h["title"] == "Pharynx")
    r = lib.read("gray", pharynx["id"], None, 0, 24000)
    assert r["pdf_pages"] == [40, 45] and r["printed_pages"] == [12, 17]
    assert r["section_path"] == "Head and Neck › Pharynx"
    assert r["text"].startswith("[p. 12]\nPharynx")
    assert "End of the larynx" not in r["text"]
    assert "[p. 13]" in r["text"] and "[p. 17]" in r["text"]
    assert "Last pharyngeal words" in r["text"] and "Oesophagus The" not in r["text"]
    assert r["missing_pages"] == [] and r["parsing"] is False
    assert r["next_offset"] is None and r["total_chars"] == len(r["text"])


def test_read_pages_printed_and_pdf_and_missing(lib):
    r = lib.read("gray", None, "12-13", 0, 24000)
    assert r["pdf_pages"] == [40, 41] and r["text"].startswith("[p. 12]\nEnd of the larynx")
    r = lib.read("gray", None, "pdf:2-3", 0, 24000)
    assert r["printed_pages"] is None and r["text"].startswith("[pdf p. 2]")
    r = lib.read("guyton", None, "pdf:2-4", 0, 24000)
    assert r["missing_pages"] == [3] and "[pdf p. 3]" not in r["text"]
    assert r["message"] and not _INTERNAL.search(r["message"])
    for bad in ("pdf:0-2", "pdf:5-2", "pdf:2-99", "abc"):
        with pytest.raises(DomainError):
            lib.read("guyton", None, bad, 0, 100)
    with pytest.raises(DomainError):
        lib.read("guyton", None, None, 0, 100)


def test_read_section_over_300_pages_refused(tmp_path, make_book):
    books = tmp_path / "Books"
    books.mkdir()
    make_book(pages=320, toc=[[1, "Everything", 1], [2, "A", 2], [2, "B", 100], [2, "C", 200],
                              [2, "D", 250], [2, "E", 300], [2, "F", 310], [2, "G", 315],
                              [2, "H", 316], [2, "I", 317], [2, "J", 318], [2, "K", 319],
                              [2, "L", 320], [2, "M", 320], [2, "N", 320], [2, "O", 320],
                              [2, "P", 320]], path=books / "Big.pdf")
    lib = Library(tmp_path / "library", [books], tmp_path / "s.json")
    lib.refresh(force=True, wait=None)
    with pytest.raises(DomainError) as e:
        lib.read("big", "h0", None, 0, 100)
    assert e.value.code == "RANGE"
    assert e.value.message == "That section is 320 pages long. Pick a smaller part from its sub-headings."
    assert e.value.remedy == "Call library_map on it."


def test_read_section_paginates(lib):
    head = lib.map("gray", None, 1, 0, 100)["headings"][0]
    full = lib.read("gray", head["id"], None, 0, 24000)
    first = lib.read("gray", head["id"], None, 0, 500)
    assert first["next_offset"] == 500 and len(first["text"]) == 500
    assert first["total_chars"] == full["total_chars"] > 500
    second = lib.read("gray", head["id"], None, 500, 24000)
    assert first["text"] + second["text"] == full["text"] and second["next_offset"] is None


def test_resolve_book_by_title_fragment_and_ambiguity(lib):
    gray = lib.resolve_book("GRAY")
    assert gray["title"] == "Grays Anatomy for Students"
    assert lib.resolve_book(gray["id"])["id"] == gray["id"]
    with pytest.raises(DomainError) as e:
        lib.resolve_book("anatomy")
    assert e.value.code == "BOOK"
    assert "Grays Anatomy for Students" in e.value.message and "Netter Atlas of Human Anatomy" in e.value.message
    assert e.value.remedy == "Use one of these titles or the book id from library_status."
    with pytest.raises(DomainError) as e:
        lib.resolve_book("histology")
    assert "Guyton Physiology" in e.value.message and not _INTERNAL.search(e.value.message)


def test_setup_needed_until_settings_saved(lib):
    assert lib.status()["setup_needed"] is True and lib.status()["settings"] is None
    settings.save_library_settings(lib.settings_path, study_mode="books")
    st = lib.status()
    assert st["setup_needed"] is False and st["settings"]["study_mode"] == "books"
    assert st["message"] == "Your 3 books are ready to search."
    assert st["folders"] and st["needs_you"] == []
    assert lib.summary() == {"books": 3, "setup_needed": False}


def test_search_by_book_paginates_and_strips_control_chars(lib):
    res = lib.search("pharynx", "netter", 0, 2)
    assert res["total"] > 2 and res["next_offset"] == 2 and len(res["hits"]) == 2
    assert {h["title"] for h in res["hits"]} == {"Netter Atlas of Human Anatomy"}
    assert lib.search("\x00pharynx\x07", None, 0, 5)["total"] > 0
    assert lib.search("\x00", None, 0, 5) == {"hits": [], "total": 0, "next_offset": None}


def test_unreadable_pdf_does_not_stop_others(tmp_path, books_dir):
    (books_dir / "Physiology" / "Broken.pdf").write_bytes(b"%PDF-1.4 not really a pdf")
    lib = Library(tmp_path / "library", [books_dir], tmp_path / "s.json")
    lib.refresh(force=True, wait=None)
    by = {b["title"]: b for b in lib.status()["books"]}
    assert by["Broken"]["status"] == "unreadable"
    assert by["Guyton Physiology"]["status"] == "mapped"
    needs = lib.status()["needs_you"]
    assert any("Broken" in s for s in needs) and not any(_INTERNAL.search(s) for s in needs)


def test_refresh_throttles_and_remaps_changed_book(tmp_path, books_dir, make_book):
    lib = Library(tmp_path / "library", [books_dir], tmp_path / "s.json")
    first = lib.refresh(wait=None)
    assert len(first["mapped"]) == 3 and first["running"] is False
    assert lib.refresh().get("skipped") is True
    path = books_dir / "Physiology" / "Guyton_Physiology.pdf"
    old = lib.resolve_book("guyton")["id"]
    make_book(pages=8, toc=[[1, "Renal", 1], [1, "Acid base", 4]], path=path)
    again = lib.refresh(force=True, wait=None)
    new = lib.resolve_book("guyton")["id"]
    assert new != old and again["mapped"] == [new]
    assert not (lib.root / "books" / old).exists()
    assert lib.search("Renal", None, 0, 5)["hits"][0]["book"] == new
    assert lib.search("Membranes", "guyton", 0, 5)["total"] == 0


def test_status_reports_placeholder_plainly(lib):
    with lib.catalog.update() as state:
        state["books"]["path:/x/Moore.pdf"] = {
            "id": "path-abc", "sha256": None, "path": "/x/Moore.pdf", "size": 1, "mtime": 1,
            "title": "Moore Clinically Oriented Anatomy", "subject": "Anatomy", "pages": None,
            "status": "not_downloaded", "text_quality": None, "chapters": [], "needs_parse": []}
    st = lib.status()
    assert messages.not_downloaded("Moore Clinically Oriented Anatomy") in st["needs_you"]
    with pytest.raises(DomainError) as e:
        lib.map("moore", None, 2, 0, 10)
    assert e.value.message == messages.not_downloaded("Moore Clinically Oriented Anatomy")


def test_messages_copy():
    assert messages.not_downloaded("Gray's Anatomy for Students") == (
        "Google Drive hasn't downloaded Gray's Anatomy for Students onto this Mac yet. In Finder, "
        "right-click the Books folder and choose Make available offline, then ask me again.")
    assert messages.ready(11) == "Your 11 books are ready to search."
    assert messages.ready(11, tonight=True) == (
        "Your 11 books are ready to search. I'll read them properly tonight while your laptop is charging.")
    for s in (messages.no_folder(), messages.setup_needed(), messages.unreachable("Books"),
              messages.parsing_now("Gray", 1, 5)):
        assert s.endswith(".") and not _INTERNAL.search(s)


def test_no_folder_status(tmp_path):
    lib = Library(tmp_path / "library", [], tmp_path / "s.json")
    assert lib.refresh(force=True, wait=None)["mapped"] == []
    st = lib.status()
    assert st["books"] == [] and st["message"] == messages.no_folder()
    assert not (tmp_path / "library").exists()


def test_tools_are_listed_and_read_only(tmp_path, books_dir):
    from ankiplusmcp.server import create_server
    from ankiplusmcp.service import Service
    svc = Service(tmp_path / "work", [tmp_path], books_folders=[books_dir],
                  library_root=tmp_path / "library", library_settings=tmp_path / "s.json")
    assert books_dir.resolve() in svc.store.source_roots
    server = create_server(svc)

    async def run():
        tools = {t.name: t for t in await server.list_tools()}
        names = {"library_status", "library_map", "search_library", "read_section"}
        assert names <= set(tools)
        assert all(tools[n].annotations.readOnlyHint for n in names)
        caps = (await server.call_tool("capabilities", {})).structuredContent
        assert set(caps["library"]) == {"books", "setup_needed"} and caps["library"]["setup_needed"] is True
        st = (await server.call_tool("library_status", {})).structuredContent
        assert len(st["books"]) == 3
        hit = (await server.call_tool("search_library", {"query": "pharynx"})).structuredContent["hits"][0]
        assert hit["kind"] == "heading"
        bad = (await server.call_tool("library_map", {"book": "histology"})).structuredContent
        assert bad["error"]["code"] == "BOOK" and not bad["error"]["message"].startswith("BOOK")
        r = (await server.call_tool("read_section", {"book": "gray", "pages": "12-12"})).structuredContent
        assert r["printed_pages"] == [12, 12]
    try:
        asyncio.run(run())
    finally:
        svc.close()


def test_slow_mapping_does_not_block_and_status_reports_progress(tmp_path, books_dir):
    import time
    import pymupdf

    def slow_open(path):
        time.sleep(0.6)
        return pymupdf.open(path)

    lib = Library(tmp_path / "library", [books_dir], tmp_path / "s.json", open_doc=slow_open)
    settings.save_library_settings(lib.settings_path, study_mode="books")
    t = time.monotonic()
    res = lib.refresh(wait=0.2)
    assert time.monotonic() - t < 1.0 and res["running"] is True
    t = time.monotonic()
    assert lib.refresh(wait=0.1)["running"] is True  # a second call joins, does not queue behind a lock
    assert time.monotonic() - t < 0.5
    st = lib.status()
    assert st["message"].startswith("I'm still getting your books ready")
    assert not any(b["searchable"] for b in st["books"] if b["status"] == "pending")
    for _ in range(40):
        st = lib.status()
        if " of 3 done" in st["message"]:
            break
        time.sleep(0.1)
    assert " of 3 done. You can already search" in st["message"]
    done = lib.refresh(force=True, wait=None)
    assert done["running"] is False and lib.status()["message"] == messages.ready(3)


def test_hash_timeout_and_placeholder_before_mapping(tmp_path, books_dir, monkeypatch):
    from ankiplusmcp.library import library as libmod
    lib = Library(tmp_path / "library", [books_dir], tmp_path / "s.json")
    path = str(books_dir / "Physiology" / "Guyton_Physiology.pdf")
    real = lib.catalog.rescan

    def rescan(folders, **kw):
        out = real(folders, **kw)
        out["unreachable"].append(path)
        return out
    monkeypatch.setattr(lib.catalog, "rescan", rescan)
    monkeypatch.setattr(libmod, "is_placeholder", lambda st: True)
    lib.refresh(force=True, wait=None)
    st = lib.status()
    assert messages.still_fetching("Guyton Physiology") in st["needs_you"]
    assert {b["status"] for b in st["books"]} == {"not_downloaded"}
    monkeypatch.setattr(libmod, "is_placeholder", lambda st: False)
    lib.refresh(force=True, wait=None)
    assert {b["status"] for b in lib.status()["books"]} == {"mapped"}


def test_ambiguous_missing_books_say_more_than_one(lib):
    with lib.catalog.update() as state:
        for r in state["books"].values():
            if r["subject"] == "Anatomy":
                r["status"] = "missing"
    with pytest.raises(DomainError) as e:
        lib.resolve_book("anatomy")
    assert e.value.message.startswith("More than one book matches")


def test_ready_tonight_agrees_with_the_number_of_books():
    assert messages.ready(1, tonight=True) == (
        "Your book is ready to search. I'll read it properly tonight while your laptop is charging.")
    assert messages.ready(2, tonight=True).endswith("I'll read them properly tonight while your laptop is charging.")


def test_library_map_limit_and_title_cap_keep_results_small(tmp_path, books_dir, lib):
    from ankiplusmcp.server import create_server
    from ankiplusmcp.service import Service
    long = "Pharynx " * 40
    m = lib._map(lib.resolve_book("gray")["id"])
    m["headings"][0]["title"] = long
    assert len(lib.map("gray")["headings"][0]["title"]) <= 120
    svc = Service(tmp_path / "work", [tmp_path], books_folders=[books_dir],
                  library_root=tmp_path / "library", library_settings=tmp_path / "s.json")
    server = create_server(svc)

    async def run():
        tools = {t.name: t for t in await server.list_tools()}
        assert tools["library_map"].inputSchema["properties"]["limit"]["maximum"] == 200
    try:
        asyncio.run(run())
    finally:
        svc.close()


def test_orphan_sweep_skips_an_empty_catalog(tmp_path):
    root = tmp_path / "library"
    lib = Library(root, [], tmp_path / "s.json")
    lib.index.replace_pages("abc123456789", [(1, "layer", "Constrictor muscles of the wall")])
    lib.catalog.path.write_text("{not json", "utf-8")  # unreadable: loads as an empty library
    lib.refresh(force=True, wait=None)
    assert lib.index.books() == {"abc123456789"}
