"""The companion skill reaches hosts that cannot install skills, through get_guidance."""
import importlib.util
from pathlib import Path
from ankiplusmcp.server import API, COMPANION_REFERENCES, INSTRUCTIONS
from ankiplusmcp.service import Service

ROOT = Path(__file__).parents[2]


def test_companion_topics_serve_the_skill(tmp_path):
    s = Service(tmp_path/'work', [tmp_path])
    try:
        api = API(s)
        assert 'companion' in api.capabilities()['guidance_topics']
        text = api.get_guidance('companion')['text']
        assert (ROOT/'skills/ankiplusmcp/SKILL.md').read_text() in text
        assert 'get_guidance' in text.splitlines()[0]
        for topic in COMPANION_REFERENCES:
            assert api.get_guidance(topic)['text'] == (ROOT/'skills/ankiplusmcp/references'/f'{topic}.md').read_text()
            assert f'references/{topic}.md' in text
    finally:
        s.close()


def test_instructions_point_at_the_companion():
    assert 'get_guidance' in INSTRUCTIONS and '"companion"' in INSTRUCTIONS


def test_packaged_copy_matches_the_skill():
    spec = importlib.util.spec_from_file_location('cv', ROOT/'scripts/check_versions.py')
    cv = importlib.util.module_from_spec(spec); spec.loader.exec_module(cv)
    assert cv.companion_drift(ROOT) == []


def test_entry_point_results_carry_the_companion_pointer(tmp_path):
    """Bridged hosts drop server instructions, so the pointer must ride in tool results too."""
    from ankiplusmcp.server import GUIDANCE_HINT
    assert 'get_guidance' in GUIDANCE_HINT and '"companion"' in GUIDANCE_HINT
    s = Service(tmp_path/'work', [tmp_path])
    try:
        api = API(s)
        w = api.create_workspace(text='Slide 1\nThe pharynx has three parts.')
        for result in (api.capabilities(), w, api.get_workspace(w['id']), api.list_workspaces()):
            assert result['guidance'] == GUIDANCE_HINT
    finally:
        s.close()


def test_entry_point_descriptions_carry_the_companion_pointer():
    for name in ('capabilities', 'create_workspace', 'list_workspaces'):
        assert 'get_guidance' in getattr(API, name).__doc__ and 'companion' in getattr(API, name).__doc__


def test_textbook_library_guidance_is_served(tmp_path):
    s = Service(tmp_path/'work', [tmp_path])
    try:
        api = API(s)
        assert 'textbook-library' in api.capabilities()['guidance_topics']
        text = api.get_guidance('textbook-library')['text']
        assert 'conflict_rule' in text and 'read_section' in text
    finally:
        s.close()


def test_companion_keeps_context_cost_guidance(tmp_path):
    """Token-cost guidance rides with the skill, and the tool parameters it names exist."""
    s = Service(tmp_path/'work', [tmp_path])
    try:
        text = API(s).get_guidance('companion')['text']
        for needle in ('rendered preview', 'narrow query', 'expected_revision: "latest"', 'detail: "full"', 'A lecture build at a glance'):
            assert needle in text, needle
        assert text.count('references/') >= 5   # the quality and selection references stay linked
    finally:
        s.close()


def test_refactor_and_house_style_guidance_is_served(tmp_path):
    """The refactor workflow and the AnKing look reach hosts without the skill."""
    s = Service(tmp_path/'work', [tmp_path])
    try:
        api = API(s)
        assert 'refactoring-a-deck' in api.capabilities()['guidance_topics']
        refactor = api.get_guidance('refactoring-a-deck')['text']
        for needle in ('Pilot, then batches', 'suspending and tagging', 'Snapshot and readback'):
            assert needle in refactor, needle
        quality = api.get_guidance('card-quality')['text']
        for needle in ('The AnKing look', 'The source sets the ceiling', 'class="src"', 'Images on the back'):
            assert needle in quality, needle
    finally:
        s.close()
