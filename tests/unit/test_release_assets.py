"""The Claude Desktop extension and the skill zip that releases attach."""
import importlib.util
import json
from pathlib import Path
import tomllib
import zipfile

ROOT = Path(__file__).parents[2]
spec = importlib.util.spec_from_file_location('assets', ROOT/'scripts/build_release_assets.py')
assets = importlib.util.module_from_spec(spec); spec.loader.exec_module(assets)
VERSION = tomllib.loads((ROOT/'pyproject.toml').read_text())['project']['version']


def test_bundle_holds_source_manifest_and_tools(tmp_path):
    assert assets.main(['--out', str(tmp_path), '--skip-lock']) == 0
    with zipfile.ZipFile(tmp_path/f'ankiplusmcp-{VERSION}.mcpb') as z:
        names = set(z.namelist())
        manifest = json.loads(z.read('manifest.json'))
        pyproject = tomllib.loads(z.read('pyproject.toml').decode())
    assert {'manifest.json', 'server.py', 'icon.png', 'pyproject.toml', 'README.md', 'LICENSE',
            'src/ankiplusmcp/server.py', 'src/ankiplusmcp/companion/SKILL.md', 'src/cards/render/__init__.py'} <= names
    assert not any('__pycache__' in n or n.endswith('.pyc') for n in names)
    assert manifest['version'] == VERSION and manifest['server']['type'] == 'uv'
    assert len(manifest['tools']) == 39 and all(t['description'] for t in manifest['tools'])
    args = manifest['server']['mcp_config']['args']
    assert args[args.index('--source-root') + 1] == '${user_config.lecture_folders}'
    assert manifest['user_config']['lecture_folders']['multiple'] is True
    assert any(d.startswith('playwright') for d in pyproject['project']['dependencies'])


def test_skill_zip_is_one_folder_with_the_skill(tmp_path):
    target = assets.build_skill_zip(tmp_path)
    with zipfile.ZipFile(target) as z:
        names = z.namelist()
        assert 'ankiplusmcp/SKILL.md' in names
        assert {n.split('/')[0] for n in names} == {'ankiplusmcp'}
        assert z.read('ankiplusmcp/SKILL.md') == (ROOT/'skills/ankiplusmcp/SKILL.md').read_bytes()
