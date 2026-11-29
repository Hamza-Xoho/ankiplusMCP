from __future__ import annotations

import pymupdf

from ankiplusmcp.library.textclean import (
    page_text,
    quality,
    resegment_page,
    strip_page_number_lines,
)


def spaced_pdf_page(tmp_path, words):
    """Reproduce a ClearScan-style layer: every letter positioned on its own,
    with a literal space after it, tight gaps inside words, wide gaps between."""
    doc = pymupdf.open()
    page = doc.new_page()
    x = 50.0
    for word in words:
        for ch in word:
            page.insert_text((x, 100), ch, fontsize=12)
            adv = pymupdf.get_text_length(ch, fontsize=12)
            page.insert_text((x + adv, 100), " ", fontsize=12)
            x += adv + 0.5
        x += 8
    return page


def test_quality_classes():
    assert quality("") == "none"
    assert quality("T E M PORAL A N D  IN F RA T EM P O RAL F OSS AE " * 3) == "spaced"
    assert quality("The pharynx is a musculofascial half-cylinder that links the oral and nasal cavities.") == "good"


def test_resegment_repairs_letter_spaced_layer(tmp_path):
    page = spaced_pdf_page(tmp_path, ["TEMPORAL", "AND", "INFRATEMPORAL", "FOSSAE"] * 2)
    assert quality(page.get_text()) == "spaced"  # fixture really reproduces the problem
    assert "TEMPORAL AND INFRATEMPORAL FOSSAE" in resegment_page(page)
    text, origin = page_text(page)
    assert origin == "repaired" and "TEMPORAL AND INFRATEMPORAL FOSSAE" in text


def test_good_page_is_unchanged_and_none_is_flagged(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 100), "The pharynx is a musculofascial half-cylinder that links cavities.", fontsize=11)
    text, origin = page_text(page)
    assert origin == "layer" and "pharynx" in text
    assert page_text(doc.new_page()) == ("", "none")


def test_strip_page_number_lines():
    assert strip_page_number_lines("Pharynx\n1042\nnext") == "Pharynx\nnext"
    assert strip_page_number_lines("In 1984 it\n12345\n") == "In 1984 it\n12345\n"


def test_function_word_heavy_prose_is_good():
    para = ("It is in the neck and is a tube of muscle that is open to the nose, the mouth "
            "and the larynx; it is lined by mucosa and it is supplied by the vagus as well as by C1 to C3. ")
    assert quality(para * 2) == "good"


def test_resegment_keeps_normal_word_gaps():
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 100), "The pharynx is a musculofascial tube", fontsize=11)
    assert "pharynx is" in resegment_page(page)
