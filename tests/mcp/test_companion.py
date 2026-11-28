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
