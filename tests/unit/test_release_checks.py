from pathlib import Path
import importlib.util
import json

ROOT = Path(__file__).parents[2]
spec = importlib.util.spec_from_file_location('cv', ROOT/'scripts/check_versions.py')
cv = importlib.util.module_from_spec(spec); spec.loader.exec_module(cv)


def test_repo_versions_agree():
    v = cv.versions(ROOT)
    assert v['package.json'] == v['pyproject.toml'] == v['mcpb/manifest.json']


def test_mismatch_is_reported(tmp_path):
    (tmp_path/'package.json').write_text(json.dumps({'version': '1.0.0'}))
    (tmp_path/'pyproject.toml').write_text('[project]\nversion = "1.0.1"\n')
    assert len(set(cv.versions(tmp_path).values())) == 2
    assert cv.main(tmp_path) == 1


def test_plugin_manifests_carry_the_release_version():
    v = cv.versions(ROOT)
    assert v['.claude-plugin/plugin.json'] == v['plugins/ankiplusmcp-skill/.claude-plugin/plugin.json'] == v['pyproject.toml']


def test_skill_plugin_copy_drift_is_reported(tmp_path):
    for rel in ('skills/ankiplusmcp', *cv.COPIES):
        (tmp_path/rel).mkdir(parents=True)
        (tmp_path/rel/'SKILL.md').write_text('same')
    assert cv.companion_drift(tmp_path) == []
    (tmp_path/cv.COPIES[1]/'SKILL.md').write_text('stale')
    assert cv.companion_drift(tmp_path) == [f'{cv.COPIES[1]}: SKILL.md']
