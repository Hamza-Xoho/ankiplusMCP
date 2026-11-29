"""OCR engine choice and the OCRia-nano adapter, with a fake LiteParse (no model, no network)."""
from types import SimpleNamespace as NS
import pytest
from PIL import Image, ImageDraw
from cards.common.errors import CardsError
from cards.extract import ocr

pytestmark = pytest.mark.ocria


def test_default_prefers_ocria_then_tesseract(monkeypatch):
    monkeypatch.delenv('ANKIPLUSMCP_OCR_BACKEND', raising=False)
    have = {'ocria-nano': True, 'tesseract': True}
    monkeypatch.setattr(ocr, 'available', lambda name: have[name])
    assert ocr.backend() == 'ocria-nano'
    have['ocria-nano'] = False
    assert ocr.backend() == 'tesseract'
    have['tesseract'] = False
    assert ocr.backend() == 'ocria-nano'      # neither: name the default engine's fix


def test_switch_overrides_and_rejects_unknown(monkeypatch):
    monkeypatch.setenv('ANKIPLUSMCP_OCR_BACKEND', 'Tesseract')
    assert ocr.backend() == 'tesseract'
    monkeypatch.setenv('ANKIPLUSMCP_OCR_BACKEND', 'easyocr')
    with pytest.raises(CardsError):
        ocr.backend()


def _item(text, x, y, w, h, conf=0.9, words=None):
    return NS(text=text, x=x, y=y, width=w, height=h, confidence=conf, words=words or [])


def _fake(monkeypatch, items, page=(400, 200)):
    result = NS(pages=[NS(width=page[0], height=page[1], text_items=items)])
    monkeypatch.setattr(ocr, '_ocria_parser', lambda: NS(parse=lambda data: result))


def test_split_phrase_items_on_one_line_merge_into_one_label(monkeypatch):
    # OCRia returns "Superior mesenteric" and "ganglia" as two items on one line.
    _fake(monkeypatch, [_item('Superior mesenteric', 10, 50, 150, 20), _item('ganglia', 170, 51, 60, 20)])
    words = ocr._ocria_words(Image.new('RGB', (400, 200), 'white'), 20, 2)
    assert len({w['line_id'] for w in words}) == 1
    assert [m['text'] for m in ocr.merge_line_words(words)] == ['Superior mesenteric ganglia']


def test_paragraph_item_splits_into_lines_and_far_labels_stay_apart(monkeypatch):
    para = _item('Acinar cells Ductal cells', 10, 10, 120, 50, words=[
        NS(text='Acinar', x=10, y=10, width=50, height=20), NS(text='cells', x=65, y=10, width=40, height=20),
        NS(text='Ductal', x=10, y=40, width=50, height=20), NS(text='cells', x=65, y=40, width=40, height=20)])
    _fake(monkeypatch, [para, _item('Lumen', 330, 12, 50, 20)])
    merged = ocr.merge_line_words(ocr._ocria_words(Image.new('RGB', (400, 200), 'white'), 20, 2))
    assert sorted(m['text'] for m in merged) == ['Acinar cells', 'Ductal cells', 'Lumen']


def test_coordinates_scale_and_low_confidence_drops(monkeypatch):
    _fake(monkeypatch, [_item('Nucleus', 100, 50, 80, 20), _item('vv', 10, 10, 10, 10, conf=0.1)], page=(400, 200))
    (w,) = ocr._ocria_words(Image.new('RGB', (800, 400), 'white'), 20, 2)
    assert (w['text'], w['left'], w['top'], w['width'], w['height'], w['conf']) == ('Nucleus', 200, 100, 160, 40, 90.0)


def test_extract_runs_one_ocria_pass_in_label_space(monkeypatch, tmp_path):
    monkeypatch.setenv('ANKIPLUSMCP_OCR_BACKEND', 'ocria-nano')
    calls = []
    monkeypatch.setattr(ocr, '_words', lambda *a, **k: pytest.fail('tesseract must not run'))
    def fake(im, min_conf, min_len):
        calls.append(im.size)
        return ocr._group_lines([{'text': 'Ribosome', 'conf': 95.0, 'left': 100, 'top': 40, 'width': 80, 'height': 20}])
    monkeypatch.setattr(ocr, '_ocria_words', fake)
    path = tmp_path / 'f.png'; Image.new('RGB', (400, 200), 'white').save(path)
    out = ocr.extract(path)
    assert calls == [(400, 200)] and out['psm_used'] == 'ocria-nano'
    (r,) = out['regions']
    assert r['text'] == 'Ribosome' and abs(r['left'] - (100 / 400 - .004)) < 1e-3


@pytest.mark.skipif(not ocr.available('ocria-nano'), reason='liteparse not installed')
def test_real_model_reads_a_label():
    try:
        if ocr._ocria_model() is None:
            pytest.skip('OCRia-nano model not downloaded')
    except Exception:
        pytest.skip('liteparse cannot list models')
    im = Image.new('RGB', (600, 160), 'white')
    from PIL import ImageFont
    ImageDraw.Draw(im).text((20, 50), 'Greater splanchnic nerve', fill='black', font=ImageFont.load_default(size=40))
    text = ' '.join(m['text'] for m in ocr.merge_line_words(ocr._ocria_words(im, 20, 2))).lower()
    assert 'splanchnic' in text
