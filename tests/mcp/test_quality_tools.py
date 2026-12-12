"""Note type kit, AnKing-look warnings, back images, native figures and the refactor ledger."""
import io
import re
import time
import pytest
from PIL import Image
from ankiplusmcp.server import API
from ankiplusmcp.service import Service
from ankiplusmcp.store import DomainError
from ankiplusmcp.style import NAME, STYLE_VERSION


@pytest.fixture
def service(tmp_path):
    s = Service(tmp_path/'work', [tmp_path])
    yield s
    s.close()


def wait(service, w, job, timeout=10):
    deadline = time.monotonic() + timeout
    while True:
        result = service.jobs.get(w, job['id'])
        if result['status'] not in ('queued', 'running') or time.monotonic() > deadline: break
        time.sleep(.02)
    assert result['status'] == 'completed', result
    return result['result']


def test_kit_matches_create_model_and_ships_nothing_personal(service):
    kit = API(service).get_note_type_kit()
    assert kit['model_name'] == NAME and kit['in_order_fields'] == ['Text', 'Extra'] and kit['is_cloze']
    template = kit['card_templates'][0]
    assert set(template) == {'Name', 'Front', 'Back'}
    assert '{{cloze:Text}}' in template['Front'] and '{{Extra}}' in template['Back']
    assert f'ankiplus-style {STYLE_VERSION}' in kit['css'] and '#extra .src' in kit['css']
    shipped = kit['css'] + template['Front'] + template['Back']
    for personal in ('<script', 'amboss', 'data-addon', '/Users/', 'BMC', 'ColdRecall'):
        assert personal.lower() not in shipped.lower(), personal
    assert 'existing' not in kit


def test_kit_compares_existing_css(service):
    api = API(service)
    assert api.get_note_type_kit(existing_css='.card { color: red }')['existing'] == {
        'style_version': None, 'is_ankiplus_style': False, 'up_to_date': False}
    current = api.get_note_type_kit(existing_css=api.get_note_type_kit()['css'])['existing']
    assert current['is_ankiplus_style'] and current['up_to_date']
    assert not api.get_note_type_kit(existing_css='/* ankiplus-style 0 */')['existing']['up_to_date']


def card(ident, text, extra):
    return {'id': ident, 'fields': {'Text': text, 'Extra': extra}, 'kind': 'cloze', 'notetype': NAME, 'deck': 'D',
            'tags': [], 'action': 'create', 'note_id': None, 'card_ids': [], 'tier': None, 'source_ref': [],
            'objective': None, 'group': None, 'media': [], 'question': None, 'answer': None}


def test_look_warnings_flag_drift_and_pass_the_house_shape(service):
    w = service.store.create('cards', text='x')['id']
    good = card('good', '<b>Levator veli palatini</b> <i>{{c1::elevates}}</i> the soft palate',
                'Lifting the palate shuts off the nasopharynx.<br><img src="a.jpg"><div class="src">Soft Palate, slide 10</div>')
    bad = card('bad', 'The {{c1::a}}, {{c2::b}} and {{c3::c}} muscles',
               'The slides say it is important.<br>Line two<br>Line three<br>Line four')
    service.save_cards(w, [good, bad], 'latest')
    result = service.check_cards(w, look=True)
    codes = {(f['card_id'], f['code']) for f in result['findings']}
    assert not any(cid == 'good' for cid, _ in codes)
    for code in ('LOOK_BOLD', 'LOOK_BLANKS', 'LOOK_EXTRA_LINES', 'LOOK_SOURCE_TALK', 'LOOK_FOOTER'):
        assert ('bad', code) in codes, code
    assert result['blockers'] == 0
    assert not any(f['code'].startswith('LOOK_') for f in service.check_cards(w)['findings'])


def test_prepare_media_makes_a_phone_sized_named_jpeg(service, tmp_path):
    w = service.store.create('cards', text='x')['id']
    src = tmp_path/'fig.png'; Image.new('RGBA', (3000, 2000), (255, 0, 0, 128)).save(src)
    artifact = service.import_image(w, str(src))['artifact']
    out = service.prepare_media(w, artifact, 'MED231 an Tensor Veli Palatini.png', crop=[0, 0, .5, 1])
    assert out['media']['filename'] == 'med231_an_tensor_veli_palatini.jpg'
    assert out['img'] == '<img src="med231_an_tensor_veli_palatini.jpg">'
    assert max(out['width'], out['height']) == 900 and out['height'] == 900  # crop made it portrait
    with Image.open(service.store.path(w, out['artifact'])) as im:
        assert im.format == 'JPEG'
    assert service.prepare_media(w, artifact, 'med231_an_tensor_veli_palatini', crop=[0, 0, .5, 1])['bytes'] == out['bytes']
    with pytest.raises(DomainError):  # same name, different picture
        service.prepare_media(w, artifact, 'med231_an_tensor_veli_palatini')
    with pytest.raises(DomainError):
        service.prepare_media(w, artifact, 'x', crop=[.5, 0, .2, 1])


def test_native_export_keeps_the_embedded_resolution(service, tmp_path):
    import pymupdf
    buf = io.BytesIO(); Image.new('RGB', (1800, 1200), 'white').save(buf, 'PNG')
    pdf = tmp_path/'l.pdf'
    with pymupdf.open() as doc:
        page = doc.new_page(width=960, height=540)
        page.insert_image(pymupdf.Rect(100, 80, 400, 280), stream=buf.getvalue()); doc.save(pdf)
    w = service.store.create('lecture', source_path=str(pdf))['id']
    native = wait(service, w, service.export_figures(w, native=True))['figures']
    assert [(f['width'], f['height'], f.get('native')) for f in native] == [(1800, 1200, True)]
    rendered = wait(service, w, service.export_figures(w, zoom=1))['figures']
    assert rendered[0]['width'] < 400  # rendering at zoom 1 loses the pixels


def note(nid, text, extra='', tags=(), cards=(1,), model='AnkiPlus Cloze'):
    return {'noteId': nid, 'modelName': model, 'tags': list(tags), 'cards': list(cards),
            'fields': {'Text': {'value': text, 'order': 0}, 'Extra': {'value': extra, 'order': 1}}}


def test_snapshot_and_readback_catch_what_a_refactor_can_break(service):
    w = service.store.create('cards', text='x')['id']
    before = [note(1, 'A {{c1::alpha}} and {{c2::beta}}', 'long ' * 40, cards=(11, 12)),
              note(2, 'B {{c1::gamma}}', cards=(21,)),
              note(3, 'C {{c1::delta}}', cards=(31,)),
              note(4, 'D {{c1::eps}}', cards=(41,))]
    stats = [{'cid': 11, 'nid': 1, 'type': 2, 'queue': 2, 'interval': 30},
             {'cid': 21, 'nid': 2, 'type': 2, 'queue': 2, 'interval': 10}]
    assert service.save_snapshot(w, 'L004', before, stats) == {'snapshot': 'refactor/L004/before.json', 'notes': 4, 'cards': 2}
    with pytest.raises(DomainError):
        service.save_snapshot(w, 'L004', before)
    tag = 'X::refactor::2026-12'
    after = [note(1, '<b>A</b> {{c1::alpha}} and {{c2::beta}}', 'Short.<br><img src="a.jpg"><div class="src">s</div>', [tag], (11, 12)),
             note(2, 'B {{c1::GAMMA}}', '', [tag], (21,)),
             note(3, 'C {{c2::delta}}', '', [], (31,)),
             note(9, 'New {{c1::zeta}}', '', [tag], (91,))]
    stats_after = [{'cid': 11, 'nid': 1, 'type': 2, 'queue': 2, 'interval': 30},
                   {'cid': 21, 'nid': 2, 'type': 0, 'queue': 0, 'interval': 0}]
    report = service.compare_readback(w, 'L004', after, stats_after, media_names=['b.jpg'], required_tags=[tag])
    found = {(p['note_id'], p['code']) for p in report['problems']}
    assert (2, 'ANSWER_CHANGED') in found and (2, 'HISTORY_RESET') in found
    assert (3, 'CLOZE_LOST') in found and (3, 'UNTAGGED') in found and (3, 'CLOZE_ADDED') in found
    assert (4, 'NOT_READ_BACK') in found and (0, 'MISSING_MEDIA') in found
    assert not any(nid == 1 for nid, _ in found)
    assert report['new_notes'] == [9]
    assert report['extra_words_avg']['before'] > report['extra_words_avg']['after']
    approved = service.compare_readback(w, 'L004', after, changed_answers_ok=[2])
    assert (2, 'ANSWER_CHANGED') not in {(p['note_id'], p['code']) for p in approved['problems']}
    assert 'next' in approved  # no media list given
    with pytest.raises(DomainError):
        service.save_snapshot(w, 'L005', [{'noteId': 5, 'fields': {'Text': {'value': 'cut', 'truncated': True}}}])
    with pytest.raises(DomainError):
        service.compare_readback(w, 'L999', after)


def test_new_tools_are_registered(service):
    from ankiplusmcp.server import create_server
    import anyio
    server = create_server(service)
    tools = {t.name: t for t in anyio.run(server.list_tools)}
    for name in ('get_note_type_kit', 'prepare_media', 'save_snapshot', 'compare_readback'):
        assert name in tools, name
    assert tools['get_note_type_kit'].annotations.readOnlyHint
    assert 'native' in tools['export_figures'].inputSchema['properties']
    assert 'look' in tools['check_cards'].inputSchema['properties']
