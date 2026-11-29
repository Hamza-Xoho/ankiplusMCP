from ankiplusmcp.library.index import Index


def test_search_orders_headings_first_and_quotes_input(tmp_path):
    ix = Index(tmp_path / "i.sqlite")
    ix.replace_map("b1", [{"id": "h3", "title": "Pharynx", "pdf_page": 10, "level": 2}], [])
    ix.replace_pages("b1", [(11, "layer", "The pharynx is supplied by the vagus.")])
    hits, total = ix.search("pharynx", None, 0, 10)
    assert [h["kind"] for h in hits] == ["heading", "page"] and total == 2
    assert hits[0]["ref"] == "h3" and hits[0]["pdf_page"] == 10 and hits[1]["pdf_page"] == 11
    assert "**pharynx**" in hits[1]["snippet"].lower()
    assert ix.search("vagus (CN X)", None, 0, 10) == ([], 0)
    assert ix.search("vagus", None, 0, 10)[1] == 1
    assert ix.search('"', None, 0, 10) == ([], 0)
    assert ix.search("   ", None, 0, 10) == ([], 0)


def test_order_across_kinds_paginates(tmp_path):
    ix = Index(tmp_path / "i.sqlite")
    ix.replace_map("b", [{"id": "h1", "title": "Nerve", "pdf_page": 1, "level": 1}],
                   [{"label": "1-1", "text": "A nerve diagram", "pdf_page": 2}])
    ix.replace_pages("b", [(3, "layer", "nerve text")])
    kinds = [ix.search("nerve", None, i, 1)[0][0]["kind"] for i in range(3)]
    assert kinds == ["heading", "caption", "page"]
    assert ix.search("nerve", None, 3, 1)[0] == []


def test_replace_pages_is_idempotent_and_drop_book_clears(tmp_path):
    ix = Index(tmp_path / "i.sqlite")
    rows = [(1, "layer", "alpha beta"), (2, "ocr", "gamma")]
    ix.replace_pages("b", rows)
    ix.replace_pages("b", rows)
    ix.replace_pages("b", [(2, "parse", "delta")])
    assert ix.search("gamma", None, 0, 10) == ([], 0)
    assert ix.search("alpha", None, 0, 10)[1] == 1
    assert ix.pages("b", 1, 5) == [
        {"pdf_page": 1, "origin": "layer", "text": "alpha beta"},
        {"pdf_page": 2, "origin": "parse", "text": "delta"},
    ]
    ix.replace_map("b", [{"id": "h1", "title": "Alpha", "pdf_page": 1, "level": 1}], [])
    ix.replace_map("b", [{"id": "h1", "title": "Alpha", "pdf_page": 1, "level": 1}], [])
    ix.replace_pages("c", [(1, "layer", "alpha")])
    assert ix.search("alpha", None, 0, 10)[1] == 3
    assert ix.search("alpha", "c", 0, 10)[1] == 1
    ix.drop_book("b")
    assert ix.search("alpha", None, 0, 10)[1] == 1
    assert ix.pages("b", 1, 5) == []


def test_search_is_bounded(tmp_path):
    ix = Index(tmp_path / "i.sqlite")
    ix.replace_pages("b", [(n, "layer", "cell " * 50) for n in range(1, 3001)])
    hits, total = ix.search("cell", None, 0, 20)
    assert len(hits) == 20 and total == 1000


def test_diacritics_and_two_connections(tmp_path):
    a, b = Index(tmp_path / "i.sqlite"), Index(tmp_path / "i.sqlite")
    a.replace_pages("b", [(1, "layer", "Müller cells")])
    assert b.search("muller", None, 0, 5)[1] == 1
