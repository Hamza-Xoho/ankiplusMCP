from ankiplusmcp.library.pdfmap import (
    bookmark_headings, build_headings, captions, chapters, detect_headings,
    _DIGIT_LINE, page_map, pdf_page_for, printed_page, sparse,
)
from ankiplusmcp.library.textclean import page_text


def test_bookmarks_give_headings_with_end_pages(make_book):
    doc = make_book(pages=30, toc=[[1, 'Head and neck', 3], [2, 'Pharynx', 10], [1, 'Thorax', 20]])
    h = build_headings(doc)
    assert [(x['title'], x['pdf_page'], x['end_page'], x['level']) for x in h] == [
        ('Head and neck', 3, 19, 1), ('Pharynx', 10, 19, 2), ('Thorax', 20, 30, 1)]
    assert [x['id'] for x in h] == ['h0', 'h1', 'h2']
    assert all(x['source'] == 'bookmark' for x in h)


def test_invalid_bookmark_pages_are_dropped(make_book, monkeypatch):
    doc = make_book(pages=5)
    monkeypatch.setattr(type(doc), 'get_toc', lambda self, simple=True: [
        [1, 'A', 1], [1, 'Bad', -1], [1, 'Beyond', 999], [1, '', 2]], raising=False)
    assert [x['title'] for x in bookmark_headings(doc)] == ['A']


def test_far_apart_same_offset_runs_are_not_bridged(make_book):
    doc = make_book(pages=130, printed_offset=2)
    for n in range(10, 120):
        p = doc[n - 1]
        for b in p.get_text('blocks'):
            if b[1] > 800:
                p.add_redact_annot(pymupdf_rect(b))
        p.apply_redactions()
    m = page_map(doc)
    assert len(m) == 2 and printed_page(m, 60) is None


def test_front_matter_chapter_and_empty_book(make_book):
    doc = make_book(pages=40, toc=[[1, 'One', 6], [1, 'Two', 20]])
    ch = chapters(build_headings(doc), 40)
    assert [(c['title'], c['pdf_start'], c['pdf_end']) for c in ch] == [
        ('Front matter', 1, 5), ('One', 6, 19), ('Two', 20, 40)]
    assert chapters([], 0) == []


def test_caption_text_leading_punctuation_is_stripped(make_book):
    caps = captions(None, {3: 'Fig. 8.1: - The larynx'})
    assert caps[0]['text'] == 'The larynx'


def test_sparse_bookmarks_are_filled_from_font_sizes(make_book):
    doc = make_book(pages=60, toc=[[1, 'Head and neck', 1]],
                    drawn_headings={5: ('Pharynx', 20), 9: ('Larynx', 20), 12: ('Muscles', 16)})
    assert sparse(doc, doc.get_toc(simple=True))
    h = build_headings(doc)
    titles = [(x['title'], x['level'], x['source']) for x in h]
    assert ('Pharynx', 2, 'detected') in titles and ('Muscles', 3, 'detected') in titles
    assert [x['pdf_page'] for x in h] == sorted(x['pdf_page'] for x in h)
    assert [x['id'] for x in h] == [f'h{i}' for i in range(len(h))]


def test_running_headers_are_not_headings(make_book):
    dh = {n: ('Anatomy Review', 18) for n in range(1, 41)}
    dh[7] = ('Real Heading', 20)
    doc = make_book(pages=40, drawn_headings=dh)
    got = detect_headings(doc, range(1, 41))
    assert [x['title'] for x in got] == ['Real Heading']


def test_detect_uses_texts_to_skip_blank_pages(make_book):
    doc = make_book(pages=30, drawn_headings={4: ('Heading', 20)})
    texts = {n: page_text(doc[n - 1])[0] for n in range(1, 31)}
    assert [x['title'] for x in detect_headings(doc, range(1, 31), texts)] == ['Heading']


def test_printed_page_mapping_from_footer_digits(make_book):
    doc = make_book(pages=40, printed_offset=28, printed_from=5)
    m = page_map(doc)
    assert printed_page(m, 30) == 2 and pdf_page_for(m, 2) == 30 and printed_page(m, 2) is None
    assert m == [{'pdf_start': 29, 'pdf_end': 40, 'offset': 28}]


def test_page_map_splits_where_offset_changes(make_book):
    doc = make_book(pages=20, printed_offset=2)
    # second half renumbered: offset 5 from page 11
    for n in range(11, 21):
        p = doc[n - 1]
        for b in p.get_text('blocks'):
            if b[1] > 800:
                p.add_redact_annot(pymupdf_rect(b))
        p.apply_redactions()
        p.insert_text((290, 815), str(n - 5), fontsize=10, fontname='helv')
    m = page_map(doc)
    assert [x['offset'] for x in m] == [2, 5]
    assert printed_page(m, 5) == 3 and printed_page(m, 15) == 10


def pymupdf_rect(b):
    import pymupdf
    return pymupdf.Rect(b[:4])


def test_page_map_uses_numeric_labels(make_book):
    doc = make_book(pages=12)
    doc.set_page_labels([{'startpage': 0, 'prefix': '', 'style': 'D', 'firstpagenum': 7}])
    m = page_map(doc)
    assert printed_page(m, 1) == 7 and pdf_page_for(m, 19) is None and pdf_page_for(m, 9) == 3


def test_page_map_empty_without_numbers(make_book):
    assert page_map(make_book(pages=10)) == []


def test_captions_and_chunked_chapters(make_book):
    doc = make_book(pages=300, captions={44: 'Fig. 8.12 The pharyngeal constrictors',
                                         50: 'Figure 8.12 duplicate later'})
    texts = {n: page_text(doc[n - 1])[0] for n in (43, 44, 50)}
    caps = captions(doc, texts)
    assert caps == [{'label': '8.12', 'text': 'The pharyngeal constrictors', 'pdf_page': 44}]
    ch = chapters(build_headings(doc), 300)
    assert len(ch) == 6 and ch[0] == {'n': 1, 'title': 'Pages 1–50', 'pdf_start': 1, 'pdf_end': 50}
    assert ch[-1]['pdf_end'] == 300


def test_long_level_one_span_is_split_and_short_ones_kept(make_book):
    doc = make_book(pages=300, toc=[[1, 'Short', 1], [1, 'Long', 11]])
    ch = chapters(build_headings(doc), 300)
    assert ch[0] == {'n': 1, 'title': 'Short', 'pdf_start': 1, 'pdf_end': 10}
    assert ch[1]['title'].startswith('Long (pages 11–') and ch[-1]['pdf_end'] == 300
    assert [c['n'] for c in ch] == list(range(1, len(ch) + 1))


def _spaced(n: int) -> str:
    """How Gray's text layer writes printed numbers: digit groups split by single spaces."""
    s = str(n)
    return {4: f"{s[0]} {s[1:]}", 3: f"{s[0]} {s[1:]}"}.get(len(s), s)


def test_page_map_reads_printed_numbers_written_with_spaces():
    import pymupdf
    doc = pymupdf.open()
    numbered = {n: n - 2 for n in range(98, 108)} | {n: n - 6 for n in range(1052, 1060)}
    for n in range(1, 1061):
        page = doc.new_page(width=595, height=842)
        if n in numbered:
            page.insert_text((290, 815), _spaced(numbered[n]), fontsize=10)
    doc[1199 - 1060 + 50].insert_text((300, 830), "1 1 46", fontsize=10)  # a stray spaced number
    m = page_map(doc)
    assert printed_page(m, 101) == 99 and printed_page(m, 102) == 100 and printed_page(m, 106) == 104  # "1 04"
    assert printed_page(m, 1056) == 1050 and printed_page(m, 1059) == 1053  # "1 050"
    assert pdf_page_for(m, 1050) == 1056 and pdf_page_for(m, 101) == 103
    assert _DIGIT_LINE.match("1 1 46") and not _DIGIT_LINE.match("12  3") and not _DIGIT_LINE.match("1 2 3 4 5")


def test_all_caps_heading_outranks_mixed_case_of_the_same_size(make_book):
    doc = make_book(pages=8, drawn_headings={1: ('PHARYNX', 16), 2: ('Skeletal framework', 16),
                                             3: ('Muscles of the wall', 16), 5: ('LARYNX', 16)})
    got = {h['title']: h for h in detect_headings(doc, range(1, 9))}
    assert got['PHARYNX']['level'] < got['Skeletal framework']['level']
    assert got['PHARYNX']['end_page'] == 4  # spans past "Skeletal framework" up to LARYNX
    assert got['Skeletal framework']['end_page'] == 2 and got['LARYNX']['end_page'] == 8


def test_junk_heading_lines_are_rejected(make_book):
    doc = make_book(pages=8, drawn_headings={2: ('Constrictor muscles', 16)})
    junk = ['....... An atom', 'Ascending palatine ----/,f-1.-.J.-.Jl.=-r.f.----=:1', '12 34 56', 'a-b c.d', 'x 1 2 3 4']
    for i, line in enumerate(junk):
        doc[3 + i % 4].insert_text((72, 110), line, fontsize=16, fontname='helv')
    assert [h['title'] for h in detect_headings(doc, range(1, 9))] == ['Constrictor muscles']


def test_heading_titles_collapse_whitespace(make_book):
    from ankiplusmcp.library.pdfmap import clean_title
    assert clean_title(' 5 \rPelvis and\n Perineum\t') == '5 Pelvis and Perineum'
    doc = make_book(pages=10, toc=[[1, '5 \rPelvis and Perineum', 1], [2, 'Pelvic  floor', 4]])
    assert [h['title'] for h in build_headings(doc)] == ['5 Pelvis and Perineum', 'Pelvic floor']


def test_detected_levels_are_capped_at_three_below_the_bookmark(make_book):
    doc = make_book(pages=60, toc=[[1, 'Head and neck', 1]],
                    drawn_headings={5: ('Alpha section', 26), 9: ('Beta section', 22), 12: ('Gamma section', 19),
                                    15: ('Delta section', 16), 18: ('EPSILON PART', 16)})
    levels = {h['title']: h['level'] for h in build_headings(doc)}
    assert levels['Alpha section'] == 2 and max(levels.values()) == 4
    # merged from the top: the two smallest ranks stay distinct
    assert levels['EPSILON PART'] < levels['Delta section']
    assert levels['Gamma section'] < levels['EPSILON PART']


def test_caps_outranks_mixed_case_below_two_larger_sizes(make_book):
    doc = make_book(pages=40, toc=[[1, 'Head and neck', 1]],
                    drawn_headings={2: ('Part Two', 28), 3: ('Neck', 20), 4: ('PHARYNX', 16),
                                    5: ('Skeletal framework', 16), 7: ('Muscles of the wall', 16),
                                    9: ('LARYNX', 16), 11: ('Thorax region', 20)})
    got = {h['title']: h for h in build_headings(doc)}
    assert got['PHARYNX']['level'] < got['Skeletal framework']['level']
    assert got['PHARYNX']['end_page'] == 8  # spans past "Skeletal framework" up to LARYNX
    assert got['Part Two']['level'] < got['PHARYNX']['level'] and got['Neck']['level'] < got['PHARYNX']['level']
    assert got['Neck']['end_page'] == 10 and got['Thorax region']['end_page'] == 40


def test_chapter_local_running_header_is_not_a_heading(make_book):
    # "Head and Neck" heads every other page of a 40-page chapter in a 300-page book: under 30% of
    # the book, but clearly a running header. It must not cut PHARYNX short.
    dh = {n: ('Head and Neck', 18) for n in range(200, 240, 2)}
    dh[201] = ('PHARYNX', 22)
    dh[213] = ('LARYNX', 22)
    doc = make_book(pages=300, drawn_headings=dh)
    got = {h['title']: h for h in detect_headings(doc, range(1, 301))}
    assert 'Head and Neck' not in got
    assert got['PHARYNX']['end_page'] == 212


def test_a_heading_used_once_per_section_is_kept(make_book):
    dh = {n: ('Clinical Notes', 18) for n in range(5, 120, 15)}
    doc = make_book(pages=120, drawn_headings=dh)
    assert len(detect_headings(doc, range(1, 121))) == len(dh)


def test_figure_label_noise_is_junk():
    from ankiplusmcp.library.pdfmap import _junk
    for t in ['IIĉ', 'ƋƌInferior part of', 'Lymphatic and venǾus drainage', 'part of the bre st i ƙo axilla',
              'Cervical-{x', 'joint)', "lt':ǿȀȁf='Ȃ--Vertebral artery"]:
        assert _junk(t), t
    for t in ['PHARYNX', 'Skeletal framework', '(Trigeminal nerve) [V2] [V3]', 'Muscles of the wall']:
        assert not _junk(t), t
