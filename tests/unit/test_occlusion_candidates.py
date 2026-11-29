"""Occlusion shortlist and OCR figure-quality rules (no OCR engine needed)."""
import json
import time
from PIL import Image, ImageDraw
from cards.extract import candidates, ocr


def region(text, top, left=.6, conf=99.0, height=.04, width=.25):
    return {'text': text, 'conf': conf, 'left': left, 'top': top, 'width': width, 'height': height}


# --- splitting a column of separate labels -----------------------------------------------

def test_column_of_separate_labels_is_not_merged():
    column = ['Sphenoid bone', 'Nasopharyngeal tonsil', 'Tubal elevation', 'Pharyngeal recess', 'Soft palate']
    merged = ocr.merge_stacked_lines([region(t, .05 + i * .05) for i, t in enumerate(column)])
    assert [r['text'] for r in merged] == column


def test_one_label_over_two_lines_still_merges():
    merged = ocr.merge_stacked_lines([region('Internal laryngeal nerve', .1), region('and vessels', .15),
                                      region('Glossopharyngeal n.', .4), region('(CN IX)', .45),
                                      region('Pharyngeal branch of', .7), region('[IX]', .75)])
    assert [r['text'] for r in merged] == ['Internal laryngeal nerve and vessels',
                                           'Glossopharyngeal n. (CN IX)', 'Pharyngeal branch of [IX]']


def test_all_caps_multi_line_label_still_merges():
    merged = ocr.merge_stacked_lines([region('SMOOTH', .1), region('ENDOPLASMIC', .15), region('RETICULUM', .2)])
    assert [r['text'] for r in merged] == ['SMOOTH ENDOPLASMIC RETICULUM']


def test_garbled_text_is_recognised():
    for bad in ('TIee pOSteTTOT VIewS', 'WIthT COTStrIctoTS', 'yiyieWSA', 'NattA'):
        assert ocr.garbled(bad), bad
    for good in ('Superior constrictor', 'LONGITUDINAL MUSCLES of the pharynx', 'IgA', 'mRNA',
                 'Glossopharyngeal n. (CN IX)', 'Serous demilune'):
        assert not ocr.garbled(good), good


def test_extract_drops_garbled_low_confidence_regions(monkeypatch, tmp_path):
    words = [{'text': t, 'conf': c, 'left': l, 'top': top, 'width': 160, 'height': 20, 'line_id': (0, 0, i)}
             for i, (t, c, l, top) in enumerate([('TIee pOSteTTOT', 76.8, 10, 10), ('Superior constrictor', 99.6, 10, 200),
                                                 ('Copyright', 98.7, 10, 400), ('Middle constrictor', 99.5, 10, 300)])]
    monkeypatch.setattr(ocr, 'backend', lambda: 'ocria-nano')
    monkeypatch.setattr(ocr, '_ocria_words', lambda im, a, b: [dict(w) for w in words])
    path = tmp_path / 'f.png'; Image.new('RGB', (400, 500), 'white').save(path)
    texts = [r['text'] for r in ocr.extract(path)['regions']]
    assert texts == ['Superior constrictor', 'Middle constrictor']


# --- ranking figures ----------------------------------------------------------------------

def picture(path, seed, size=(400, 300)):
    image = Image.new('RGB', size, 'white'); draw = ImageDraw.Draw(image)
    for k in range(6):
        x = (seed * 37 + k * 53) % (size[0] - 60); y = (seed * 91 + k * 29) % (size[1] - 60)
        draw.rectangle((x, y, x + 50 + k * 4, y + 40), fill=(seed * 40 % 255, k * 40, 120))
    image.save(path, format="PNG")


def figure(ident, labels, bbox=(.5, .2, .95, .8), conf=99.0):
    return {'fig_id': ident, 'file': f'figures/{ident}.png', 'bbox': list(bbox),
            'ocr_labels': [region(t, .05 + i * .07, conf=conf) for i, t in enumerate(labels)]}


def deck(tmp_path, spec):
    """spec: [(slide n, text, [(figure dict, picture seed)])]."""
    (tmp_path / 'figures').mkdir(exist_ok=True)
    slides = []
    for n, text, figs in spec:
        for fig, seed in figs:
            size = (1600, 140) if fig['bbox'][3] - fig['bbox'][1] < .2 else (400, 300)
            picture(tmp_path / fig['file'], seed, size)
        slides.append({'n': n, 'title': text.split('.')[0], 'text': text, 'word_count': len(text.split()),
                       'figures': [f for f, _ in figs]})
    return slides


CONSTRICTORS = ['Superior constrictor', 'Middle constrictor', 'Inferior constrictor', 'Pharyngeal raphe', 'Esophagus']
GAPS = ['Stylopharyngeus', 'Buccinator', 'Mylohyoid', 'Trachea']


def test_shortlist_ranks_drops_chrome_and_duplicates(tmp_path):
    logo = lambda i: (figure(f'p{i:02d}_logo', ['College'], bbox=(.0, .0, .2, .2)), 99)
    slides = deck(tmp_path, [
        (1, 'Anatomy of the Pharynx. Lecture discipline anatomy', [
            (figure('p01_f1', ['Anatomy of the Pharynx', 'Lecture Discipline Anatomy', 'Medical College'], bbox=(0, 0, 1, 1)), 1)]),
        (2, 'Contents', [(figure('p02_f1', ['Contents', 'Outline'], bbox=(0, 0, 1, .1)), 2), logo(2)]),
        (3, 'Muscles of the pharynx', [(figure('p03_f1', CONSTRICTORS), 3), logo(3)]),
        (4, 'Gaps in the wall', [(figure('p04_f1', GAPS), 4), logo(4)]),
        (5, 'Gaps in the wall again', [(figure('p05_f1', GAPS), 4)]),                    # same picture
        (6, 'Gaps recropped', [(figure('p06_f1', GAPS), 6)]),                            # same labels, new crop
        (7, 'Constrictors as text', [(figure('p07_f1', ['TIee pOSteTTOT', 'Superior', 'Middle'], conf=60), 7)]),
    ])
    ranked = candidates.assess(slides, tmp_path)
    assert [c['fig_id'] for c in ranked] == ['p03_f1', 'p04_f1']
    assert ranked[0]['rank'] == 1 and ranked[0]['clean_labels'] == 5
    assert set(ranked[1]['same_figure']) == {'p05_f1', 'p06_f1'}
    quality = {f['fig_id']: f['quality'] for s in slides for f in s['figures']}
    assert quality['p01_f1']['chrome'] == 'text_slide'
    assert quality['p02_f1']['chrome'] == 'banner'
    assert quality['p03_logo']['chrome'] == 'logo'
    assert quality['p05_f1']['duplicate_of'] == 'p04_f1' and quality['p06_f1']['duplicate_of'] == 'p04_f1'
    assert quality['p07_f1']['clean_labels'] == 0 and len(quality['p07_f1']['suspect_labels']) == 3
    brief = candidates.summary(slides, ranked)
    assert brief['occlusion_candidates'] == 2 and brief['duplicates'] == 2 and brief['page_chrome'] == 5
    assert brief['top_candidates'][0]['fig_id'] == 'p03_f1'
    assert len(json.dumps(brief)) < 4000


def test_sentence_labels_mark_a_text_box(tmp_path):
    slides = deck(tmp_path, [(1, 'Ducts', [(figure('p01_f1', [
        'Secretory acini and tubules empty into short intercalated ducts lined by cuboidal cells',
        'Several intercalated ducts join to form the striated duct', 'Excretory ducts travel in the septa']), 1)])])
    assert candidates.assess(slides, tmp_path) == []
    assert slides[0]['figures'][0]['quality']['chrome'] == 'text_slide'


def test_finished_extraction_reports_candidates(tmp_path, monkeypatch):
    import io, pymupdf
    from ankiplusmcp.service import Service
    labels = [{'text': t, 'conf': 99.0, 'left': .6, 'top': .1 + i * .1, 'width': .3, 'height': .05, 'group': i + 1}
              for i, t in enumerate(CONSTRICTORS)]
    monkeypatch.setattr(ocr, 'extract', lambda path, **kw: {'regions': [dict(l) for l in labels], 'repeated': {}})
    monkeypatch.setattr(ocr, 'engine_version', lambda: 'unknown')
    buf = io.BytesIO(); picture(buf, 3);
    pdf = tmp_path / 'l.pdf'
    with pymupdf.open() as doc:
        page = doc.new_page(width=960, height=540); page.insert_text((40, 40), 'Muscles of the pharynx')
        page.insert_image(pymupdf.Rect(500, 80, 900, 380), stream=buf.getvalue()); doc.save(pdf)
    s = Service(tmp_path / 'work', [tmp_path]); w = s.store.create('lecture', source_path=str(pdf))['id']
    def finish():
        job = s.extract_source(w); deadline = time.monotonic() + 10
        while (record := s.jobs.get(w, job['id']))['status'] in ('queued', 'running') and time.monotonic() < deadline:
            time.sleep(.02)
        assert record['status'] == 'completed', record
        return record['result']
    result = finish()
    assert result['figures']['occlusion_candidates'] == 1
    assert result['figures']['top_candidates'][0]['fig_id'] == 'p01_f1'
    assert s.read_artifact(w, result['figures']['candidates'])['text'].startswith('{')
    assert s.list_figures(w)['figures'][0]['quality']['clean_labels'] == 5
    cached = finish()                                   # a cache hit reports the same shortlist
    assert cached['cached'] is True and cached['figures'] == result['figures']
    s.close()


def test_positional_word_wraps_onto_a_title_case_line():
    merged = ocr.merge_stacked_lines([region('Superior', .1), region('Constrictor', .15),
                                      region('Greater', .4), region('Palatine Foramen', .45)])
    assert [r['text'] for r in merged] == ['Superior Constrictor', 'Greater Palatine Foramen']


def test_lone_head_noun_finishes_the_label_above():
    merged = ocr.merge_stacked_lines([region('Sublingual', .1), region('Gland', .15),
                                      region('Palatoglossal fold', .4), region('Tonsil', .45)])
    assert [r['text'] for r in merged] == ['Sublingual Gland', 'Palatoglossal fold', 'Tonsil']


def test_padded_lines_that_overlap_still_stack():
    merged = ocr.merge_stacked_lines([region('Serous', .386, height=.0373), region('demilune', .4128, height=.0373)])
    assert [r['text'] for r in merged] == ['Serous demilune']


def test_mixed_script_word_is_garbled():
    assert ocr.garbled('TபԻนlar') and not ocr.garbled('Lingúal a.') and not ocr.garbled('łypopharynx')
    for term in ('Na+/K+ ATPase', 'GTPase', 'DNase', 'tRNAs', 'miRNAs', 'snRNPs', 'DiGeorge', 'McBurney point'):
        assert not ocr.garbled(term), term


def test_crop_inside_a_larger_figure_is_a_duplicate_and_side_strips_are_chrome(tmp_path):
    labels = ['Serous acinus', 'Intercalated duct', 'Striated ducts', 'Basal laminae', 'Mucous tubule']
    slides = deck(tmp_path, [
        (2, 'Divider', [(figure('p02_f1', ['College'], bbox=(0, 0, .22, 1)), 8)]),
        (7, 'Glands', [(figure('p07_f1', labels + ['Acini'], bbox=(0, .4, 1, 1)), 1),
                       (figure('p07_f2', labels, bbox=(.55, .42, 1, 1)), 2)])])
    ranked = candidates.assess(slides, tmp_path)
    assert [c['fig_id'] for c in ranked] == ['p07_f1'] and ranked[0]['same_figure'] == ['p07_f2']
    quality = {f['fig_id']: f['quality'] for s in slides for f in s['figures']}
    assert quality['p07_f2']['duplicate_of'] == 'p07_f1' and quality['p02_f1']['chrome'] == 'banner'


def test_labelled_wide_diagram_is_not_a_banner_and_background_render_does_not_win(tmp_path):
    steps = ['Prophase', 'Metaphase', 'Anaphase', 'Telophase', 'Cytokinesis']
    slides = deck(tmp_path, [
        (3, 'Cell cycle', [(figure('p03_f1', steps, bbox=(0, .4, 1, .6)), 3)]),
        (4, 'Interphase. Interphase G1 phase S phase G2 phase', [
            (figure('p04_f1', ['Interphase', 'G1 phase', 'S phase'], bbox=(0, 0, 1, 1)), 4),   # whole-slide background render
            (figure('p04_f2', ['Interphase', 'G1 phase', 'S phase', 'G2 phase'], bbox=(.5, .3, .9, .8)), 5)])])
    ranked = candidates.assess(slides, tmp_path)
    quality = {f['fig_id']: f['quality'] for s in slides for f in s['figures']}
    assert 'chrome' not in quality['p03_f1']
    assert quality['p04_f1'].get('chrome') == 'text_slide' and 'duplicate_of' not in quality['p04_f2']
    assert {c['fig_id'] for c in ranked} >= {'p03_f1', 'p04_f2'}
