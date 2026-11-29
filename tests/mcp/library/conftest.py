"""Shared PDF fixture builder for the library tests (no binary fixtures)."""
from __future__ import annotations

import pymupdf
import pytest

_SENTENCES = [
    "The pharynx is a muscular tube that connects the nasal cavity to the oesophagus.",
    "Swallowing begins as a voluntary act and continues as a reflex through the pharynx.",
    "The larynx guards the airway and produces sound with the vocal folds.",
    "Blood supply to the region comes from branches of the external carotid artery.",
    "Sensory fibres travel with the glossopharyngeal and vagus nerves to the brainstem.",
    "Lymph from the deep tissues drains to the deep cervical nodes along the jugular vein.",
]


def _body(n: int) -> str:
    start = n % len(_SENTENCES)
    picks = [_SENTENCES[(start + i) % len(_SENTENCES)] for i in range(3)]
    return f"Page {n} notes. " + " ".join(picks)


@pytest.fixture
def make_book():
    """Return a factory building a small PDF with PyMuPDF.

    make_book(pages=..., toc=None, drawn_headings=None, printed_offset=None,
              printed_from=1, captions=None, body=None, path=None) -> Document

    toc: list of [level, title, pdf_page] passed to set_toc.
    drawn_headings: {pdf_page: (title, fontsize)} drawn near the top.
    printed_offset: draws bare digits `pdf_page - offset` at the page bottom, on
        pages >= printed_from whose printed number is at least 1.
    captions: {pdf_page: "Fig. 8.12 ..."} drawn in the body area.
    body: {pdf_page: text} overrides the default ordinary sentences.
    path: also save the PDF there and return the document opened from it.
    """
    opened: list[pymupdf.Document] = []

    def factory(pages=10, toc=None, drawn_headings=None, printed_offset=None,
                printed_from=1, captions=None, body=None, path=None):
        doc = pymupdf.open()
        for n in range(1, pages + 1):
            page = doc.new_page(width=595, height=842)
            if drawn_headings and n in drawn_headings:
                title, size = drawn_headings[n]
                page.insert_text((72, 90), title, fontsize=size, fontname="helv")
            text = (body or {}).get(n, _body(n))
            page.insert_textbox(pymupdf.Rect(72, 130, 523, 600), text, fontsize=10, fontname="helv")
            if captions and n in captions:
                page.insert_text((72, 640), captions[n], fontsize=10, fontname="helv")
            if printed_offset is not None and n >= printed_from and n - printed_offset >= 1:
                page.insert_text((290, 815), str(n - printed_offset), fontsize=10, fontname="helv")
        if toc:
            doc.set_toc(toc)
        if path is not None:
            doc.save(str(path))
            doc.close()
            doc = pymupdf.open(str(path))
        opened.append(doc)
        return doc

    yield factory
    for d in opened:
        try:
            d.close()
        except Exception:
            pass


GRAY_TOC = [[1, "Head and Neck", 30], [2, "Larynx", 35], [2, "Pharynx", 40],
            [2, "Oesophagus", 45], [1, "Thorax", 50]]
_FILLER = "The constrictor muscles overlap like stacked cups and close the cavity from above downwards."
GRAY_BODY = {
    40: "End of the larynx text with its folds and cartilages. Pharynx " + _FILLER + " " + _FILLER,
    41: "Middle of the section on the pharyngeal wall and its layers. " + _FILLER,
    45: "Last pharyngeal words before the next part begins. Oesophagus The oesophagus runs behind the trachea. " + _FILLER,
}


@pytest.fixture
def books_dir(tmp_path, make_book):
    """A Books folder with two subject folders and three small books."""
    books = tmp_path / "Books"
    (books / "Anatomy").mkdir(parents=True)
    (books / "Physiology").mkdir()
    make_book(pages=60, toc=GRAY_TOC, printed_offset=28, body=GRAY_BODY,
              path=books / "Anatomy" / "Grays_Anatomy_for_Students.pdf")
    make_book(pages=30, toc=[[1, "Upper Limb", 1], [1, "Lower Limb", 16]],
              path=books / "Anatomy" / "Netter_Atlas_of_Human_Anatomy.pdf")
    make_book(pages=12, toc=[[1, "Cells", 1], [1, "Membranes", 6]], body={3: ""},
              path=books / "Physiology" / "Guyton_Physiology.pdf")
    return books


@pytest.fixture
def lib(tmp_path, books_dir):
    from ankiplusmcp.library import Library
    library = Library(tmp_path / "library", [books_dir], tmp_path / "config" / "library-settings.json")
    refresh_all(library)
    return library


def refresh_all(library):
    """Run a full refresh and wait until the background mapping is done."""
    return library.refresh(force=True, wait=None)
