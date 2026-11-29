from pathlib import Path
import importlib.util
import json
import subprocess

ROOT = Path(__file__).parents[2]
spec = importlib.util.spec_from_file_location('release', ROOT/'scripts/release.py')
release = importlib.util.module_from_spec(spec); spec.loader.exec_module(release)


PLUGINS = ('.claude-plugin/plugin.json', 'plugins/ankiplusmcp-skill/.claude-plugin/plugin.json')


def repo(tmp_path):
    def git(*args):
        subprocess.run(['git', *args], cwd=tmp_path, check=True, capture_output=True)
    git('init', '-q', '-b', 'main')
    git('config', 'user.email', 'noreply@anthropic.com'); git('config', 'user.name', 't')
    (tmp_path/'package.json').write_text(json.dumps({'name': 'x', 'version': '0.3.1'}, indent=2) + '\n')
    (tmp_path/'mcpb').mkdir()
    (tmp_path/'mcpb'/'manifest.json').write_text('{\n  "manifest_version": "0.4",\n  "version": "0.3.1"\n}\n')
    (tmp_path/'pyproject.toml').write_text('[project]\nname = "x"\nversion = "0.3.1"\n\n[tool.x]\nversion = "keep"\n')
    for plugin in PLUGINS:
        (tmp_path/plugin).parent.mkdir(parents=True)
        (tmp_path/plugin).write_text('{\n  "name": "x",\n  "version": "0.3.1"\n}\n')
    (tmp_path/'CHANGELOG.md').write_text('# Changelog\n\n## Unreleased\n\n- A note.\n\n## 0.3.1 (2026-11-29)\n\n- Old.\n')
    git('add', '-A'); git('commit', '-qm', 'release: v0.3.1'); git('tag', 'v0.3.1')

    def commit(subject, path, body=''):
        file = tmp_path/path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(subject)
        git('add', '-A'); git('commit', '-qm', subject + ('\n\n' + body if body else ''))
    return commit


def test_docs_only_changes_do_not_release(tmp_path):
    commit = repo(tmp_path)
    commit('docs: explain things', 'docs/guide.md')
    commit('ci: faster', '.github/workflows/ci.yml')
    assert release.plan(tmp_path) is None
    assert release.plan(tmp_path, 'patch') == '0.3.2'  # a manual run can still force one


def test_shipped_changes_release_a_patch_before_1_0(tmp_path):
    commit = repo(tmp_path)
    commit('Make OCRia the default (#4)', 'src/ankiplusmcp/ocr.py')
    assert release.plan(tmp_path) == '0.3.2'
    commit('feat: auto-update (#5)', 'launcher/lib/init.mjs')
    assert release.plan(tmp_path) == '0.3.2'
    commit('feat!: new config format', 'skills/ankiplusmcp/SKILL.md')
    assert release.plan(tmp_path) == '0.4.0'


def test_rules_after_1_0():
    assert release.next_version((1, 2, 3), 'feat') == '1.3.0'
    assert release.next_version((1, 2, 3), 'breaking') == '2.0.0'
    assert release.next_version((1, 2, 3), 'patch') == '1.2.4'
    assert release.bump_kind([('fix: x', 'BREAKING CHANGE: y', [])]) == 'breaking'


def test_bump_writes_versions_and_the_changelog_section(tmp_path):
    commit = repo(tmp_path)
    commit('docs: typo', 'docs/a.md')
    commit('fix(launcher): refuse bad roots (#3)', 'launcher/lib/init.mjs')
    release.bump(tmp_path, '0.3.2', '2026-11-30')
    assert json.loads((tmp_path/'package.json').read_text())['version'] == '0.3.2'
    assert json.loads((tmp_path/'mcpb'/'manifest.json').read_text())['version'] == '0.3.2'
    assert all(json.loads((tmp_path/plugin).read_text())['version'] == '0.3.2' for plugin in PLUGINS)
    pyproject = (tmp_path/'pyproject.toml').read_text()
    assert 'version = "0.3.2"' in pyproject and 'version = "keep"' in pyproject
    text = (tmp_path/'CHANGELOG.md').read_text()
    assert '## Unreleased' not in text
    assert text.index('## 0.3.2 (2026-11-30)') < text.index('- A note.') < text.index('- fix(launcher): refuse bad roots (#3)') < text.index('## 0.3.1')
    assert 'docs: typo' not in text


def test_release_commits_are_not_listed(tmp_path):
    commit = repo(tmp_path)
    commit('release: v0.3.2', 'package.json')
    assert release.commits_since('v0.3.1', tmp_path) == []


def test_bump_records_the_skill_hash_the_launcher_computes(tmp_path):
    commit = repo(tmp_path)
    commit('fix(skill): wording (#4)', 'skills/ankiplusmcp/SKILL.md')
    commit('fix(skill): reference (#5)', 'skills/ankiplusmcp/references/a.md')
    (tmp_path/'skills'/'ankiplusmcp'/'.DS_Store').write_text('finder')
    (tmp_path/'launcher'/'lib').mkdir(parents=True)
    (tmp_path/'launcher'/'lib'/'released-skills.json').write_text('{\n  "0.3.1": "' + '0' * 64 + '"\n}\n')
    release.bump(tmp_path, '0.3.2', '2026-11-30')
    known = json.loads((tmp_path/'launcher'/'lib'/'released-skills.json').read_text())
    assert known['0.3.1'] == '0' * 64
    expected = subprocess.run(
        ['node', '--input-type=module', '-e',
         f'import {{ dirHash }} from {json.dumps(str(ROOT/"launcher/lib/init.mjs"))}; console.log(dirHash(process.argv[1]))',
         str(tmp_path/'skills'/'ankiplusmcp')],
        check=True, capture_output=True, text=True).stdout.strip()
    assert known['0.3.2'] == expected


def test_released_skills_lists_this_skill_when_its_version_is_released():
    known = json.loads((ROOT/'launcher'/'lib'/'released-skills.json').read_text())
    version = json.loads((ROOT/'package.json').read_text())['version']
    assert version in known


def test_plugin_manifest_changes_release(tmp_path):
    commit = repo(tmp_path)
    commit('fix(plugin): start the server with uv (#4)', '.claude-plugin/plugin.json')
    assert release.plan(tmp_path, 'auto') == '0.3.2'
