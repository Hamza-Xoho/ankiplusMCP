import re

import pytest

from ankiplusmcp import settings
from ankiplusmcp.library import messages
from ankiplusmcp.server import API
from ankiplusmcp.service import Service

_INTERNAL = re.compile(r"E\d|/library/|[0-9a-f]{12}|[0-9a-f]{40}|\\|[A-Z]{3,}_?[A-Z]*:|\berror\b", re.I)


def _api(tmp_path, books_dir):
    s = Service(tmp_path / "work", [tmp_path], books_folders=[books_dir], library_root=tmp_path / "library",
                library_settings=tmp_path / "config" / "library-settings.json")
    s.library.refresh(force=True, wait=None)
    return API(s), s


def test_save_settings_defaults_conflict_rule_by_mode(tmp_path, books_dir):
    api, s = _api(tmp_path, books_dir)
    st = api.save_library_settings(study_mode="slides")
    assert st["setup_needed"] is False and st["settings"]["conflict_rule"] == "slides"
    s.library.save_settings(study_mode="books")  # rule already set: kept
    assert s.library.status()["settings"]["conflict_rule"] == "slides"
    for mode, rule in (("books", "book"), ("both", None)):
        path = tmp_path / f"{mode}.json"
        lib = type(s.library)(s.library.root, [], path)
        assert lib.save_settings(study_mode=mode)["settings"]["conflict_rule"] == rule
    st = api.save_library_settings(conflict_rule="ask", current_subjects=["Anatomy"], parser="local")
    assert st["settings"]["conflict_rule"] == "ask" and st["settings"]["current_subjects"] == ["Anatomy"]


def test_both_without_rule_is_listed_then_cleared(tmp_path, books_dir):
    api, s = _api(tmp_path, books_dir)
    st = api.save_library_settings(study_mode="both")
    assert any("slides and a book disagree" in x for x in st["needs_you"])
    st = api.save_library_settings(conflict_rule="book")
    assert not any("disagree" in x for x in st["needs_you"])


def test_needs_you_lists_plain_fixes_without_codes(tmp_path, books_dir):
    api, s = _api(tmp_path, books_dir)
    with s.library.catalog.update() as state:
        state["books"]["path:/x/Moore.pdf"] = {
            "id": "path-abc", "sha256": None, "path": "/x/Moore.pdf", "size": 1, "mtime": 1,
            "title": "Moore Anatomy", "subject": None, "pages": None, "status": "access_denied",
            "text_quality": None, "chapters": [], "needs_parse": []}
        state["books"]["path:/x/Kumar.pdf"] = {**state["books"]["path:/x/Moore.pdf"], "id": "path-def",
                                              "title": "Kumar Medicine", "status": "not_downloaded"}
    s.library._unreachable = ["Books"]
    st = s.library.status()
    needs = st["needs_you"]
    assert needs[0] == messages.setup_needed()
    assert messages.unreachable("Books") in needs and messages.access_denied("Moore Anatomy") in needs
    assert messages.not_downloaded("Kumar Medicine") in needs
    assert not any(_INTERNAL.search(x) for x in needs + [st["message"]])


def test_setup_needed_visible_while_refreshing(tmp_path, books_dir, monkeypatch):
    api, s = _api(tmp_path, books_dir)
    monkeypatch.setattr(type(s.library), "refreshing", lambda self: True)
    st = s.library.status()
    assert st["needs_you"][0] == messages.setup_needed()


def test_no_folder_message_depends_on_install(monkeypatch):
    monkeypatch.setenv("ANKIPLUSMCP_INSTALL", "mcpb")
    desktop = messages.no_folder()
    assert "Settings" in desktop and "Extensions" in desktop and "Books folder" in desktop and "npx" not in desktop
    monkeypatch.delenv("ANKIPLUSMCP_INSTALL")
    code = messages.no_folder()
    assert "--books" in code and "init" in code and "Extensions" not in code
    assert "npx ankiplusmcp init" not in code  # not the documented install form; a bare init drops lecture folders
    assert "lecture folders" in code


def test_status_no_folder_uses_install_sentence(tmp_path, monkeypatch):
    from ankiplusmcp.library import Library
    monkeypatch.setenv("ANKIPLUSMCP_INSTALL", "mcpb")
    lib = Library(tmp_path / "library", [], tmp_path / "cfg.json")
    st = lib.status()
    assert st["needs_you"][0] == messages.setup_needed() and messages.no_folder() in st["needs_you"]


def test_tools_flag_setup_needed(tmp_path, books_dir):
    api, s = _api(tmp_path, books_dir)
    guidance = 'Run the library setup in get_guidance topic "textbook-library" first.'
    results = [api.library_status(), api.library_map("gray"), api.search_library("pharynx"),
               api.read_section("gray", pages="pdf:1-2")]
    for r in results:
        assert r["setup_needed"] is True and r["guidance"] == guidance
    api.save_library_settings(study_mode="books")
    for r in (api.library_status(), api.library_map("gray"), api.search_library("pharynx")):
        assert not r.get("setup_needed") and "guidance" not in r


def test_estimate_from_unparsed_pages_and_rates(tmp_path, books_dir):
    api, s = _api(tmp_path, books_dir)
    lib = s.library
    assert lib.status()["estimate"].startswith(("about", "under"))
    with lib.catalog.update() as state:
        for r in state["books"].values():
            r["chapters"] = [{"n": 1, "title": "A", "pdf_start": 1, "pdf_end": 3600, "state": "mapped"}]
            r["needs_parse"] = [1, 2, 3]
            r["status"] = "mapped"
        state["rates"] = {"layer": 1.0, "layer_pages": 10, "ocr": 20.0, "ocr_pages": 1}
    st = lib.status()
    # 3 books x (3597 text pages x 1 s + 3 OCR pages x 20 s) = 3 x 3657 s = 3 h
    assert st["estimate"] == "about 3 hours"
    with lib.catalog.update() as state:  # a stalled sample (189 s a page) is not believed
        state["rates"] = {"layer": 0.0, "layer_pages": 10, "ocr": 189.3, "ocr_pages": 1}
        for r in state["books"].values():
            r["needs_parse"] = list(range(1, 1801))
    # 3 books x 1800 OCR pages x the 2 s default = 3 h, not 3 x 1800 x 189 s = 284 h
    assert lib.status()["estimate"] == "about 3 hours"
    with lib.catalog.update() as state:
        for r in state["books"].values():
            r["chapters"][0]["state"] = "parsed"
    assert lib.status()["estimate"] is None
    with lib.catalog.update() as state:
        for r in state["books"].values():
            r["chapters"][0].update(state="mapped", pdf_end=3)
            r["needs_parse"] = []
        state.pop("rates")
    assert lib.status()["estimate"] == "under an hour"
