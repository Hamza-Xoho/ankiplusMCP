import os
import pymupdf
import pytest

from ankiplusmcp.library import Library
from ankiplusmcp.service import Service
from ankiplusmcp.store import DomainError

from conftest import refresh_all


@pytest.fixture
def figbook(tmp_path, make_book):
    books = tmp_path / "Books"
    (books / "Anatomy").mkdir(parents=True)
    path = books / "Anatomy" / "Atlas_of_Heads.pdf"
    doc = make_book(pages=20, toc=[[1, "Head", 1], [2, "Larynx", 3], [2, "Pharynx", 10], [1, "Thorax", 15]],
                    captions={4: "Fig. 8.12 The larynx from above", 11: "Fig. 8-13 The pharynx", 16: "Figure 9.1 Thorax"},
                    printed_offset=2, path=path)
    page = doc[10]  # draw an image on page 11 so a crop exists
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 40, 40), False)
    pix.set_rect(pix.irect, (200, 30, 30))
    doc.close()
    with pymupdf.open(str(path)) as d:
        d[10].insert_image(pymupdf.Rect(100, 250, 400, 500), pixmap=pix)
        d.saveIncr()
    return books


@pytest.fixture
def svc(tmp_path, figbook):
    s = Service(tmp_path / "work", [tmp_path], books_folders=[figbook], library_root=tmp_path / "lib",
                library_settings=tmp_path / "cfg" / "s.json")
    refresh_all(s.library)
    yield s
    s.close()


def _book(s):
    return s.library.resolve_book("atlas")["id"]


def test_figures_listed_by_section(svc):
    lib = svc.library
    b = _book(svc)
    allf = lib.figures("atlas")
    assert allf["total"] == 3 and allf["next_offset"] is None
    first = allf["figures"][0]
    assert first["figure"] == f"{b}:8.12" and first["label"] == "8.12" and first["pdf_page"] == 4
    assert first["printed"] == 2 and "larynx" in first["caption"]
    heads = {h["title"]: h["id"] for h in lib.map("atlas", depth=2)["headings"]}
    sub = lib.figures("atlas", section=heads["Pharynx"])
    assert [f["label"] for f in sub["figures"]] == ["8-13"] and sub["total"] == 1
    assert lib.figures("atlas", limit=2)["next_offset"] == 2
    with pytest.raises(DomainError):
        lib.figures("atlas", section="nope")


def test_get_book_figure_writes_workspace_artifact(svc, tmp_path):
    b = _book(svc)
    w = svc.store.create("cards")["id"]
    out = svc.get_book_figure(w, f"{b}:8-13")
    assert out["pdf_page"] == 11 and out["printed"] == 9 and out["images"] == 1
    assert out["artifact"] == f"media/book-{b}-8-13.png" and "pharynx" in out["caption"]
    data = svc.store.path(w, out["artifact"]).read_bytes()
    assert data.startswith(b"\x89PNG")
    assert svc.image_bytes(w, out["artifact"])
    occ = svc.build_occlusion(w, out["artifact"], [{"left": .1, "top": .1, "width": .3, "height": .2}])
    assert occ["regions"]
    plain = svc.get_book_figure(w, f"{b}:8.12", zoom=1)  # no image on the page: whole page
    assert plain["images"] == 0
    from PIL import Image
    with Image.open(svc.store.path(w, plain["artifact"])) as im:
        assert im.size == (595, 842)
    assert not list((tmp_path / "Books").rglob("*.png"))


def test_unknown_figure_is_plain_error(svc):
    w = svc.store.create("cards")["id"]
    for bad in ("nonsense", f"{_book(svc)}:99.9", "zzzz:8.12"):
        with pytest.raises(DomainError) as e:
            svc.get_book_figure(w, bad)
        assert e.value.code in ("FIGURE", "BOOK") and "/" not in e.value.message


def test_figure_on_a_page_the_file_no_longer_has_is_a_plain_error(svc, tmp_path):
    b = _book(svc)
    path = svc.library.resolve_book(b)["path"]
    with pymupdf.open() as short:  # replaced by a shorter copy before the next rescan
        short.new_page()
        data = short.tobytes()
    st = os.stat(path)
    with open(path, "wb") as f:
        f.write(data)
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))
    w = svc.store.create("cards")["id"]
    with pytest.raises(DomainError) as e:
        svc.get_book_figure(w, f"{b}:8-13")
    assert e.value.code == "BOOK" and "/" not in e.value.message and e.value.message.endswith(".")
