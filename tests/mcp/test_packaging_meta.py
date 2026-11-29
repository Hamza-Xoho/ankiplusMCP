import importlib.metadata
import tomllib
from pathlib import Path
from ankiplusmcp.service import Service
from ankiplusmcp.server import API

ROOT = Path(__file__).parents[2]


def test_version_comes_from_metadata(tmp_path):
    s = Service(tmp_path, [tmp_path])
    try:
        assert API(s).capabilities()['version'] == importlib.metadata.version('ankiplusmcp') == tomllib.loads((ROOT/'pyproject.toml').read_text())['project']['version']
    finally:
        s.close()


def test_pins_and_extras():
    project = tomllib.loads((ROOT/'pyproject.toml').read_text())['project']
    assert not any('==' in d for d in project['dependencies'])
    assert {'ocr', 'render', 'all', 'dev'} <= set(project['optional-dependencies'])
    names = ' '.join(project['dependencies']).lower()
    assert 'playwright' not in names and 'pytesseract' not in names
    assert 'platformdirs' in names and 'filelock' in names


def test_manifest_has_optional_books_folder_field():
    import json
    manifest = json.loads((ROOT/'mcpb'/'manifest.json').read_text())
    field = manifest['user_config']['books_folders']
    assert field == {
        'type': 'directory', 'title': 'Books folder',
        'description': 'Optional. The folder with your textbook PDFs. AnkiPlus reads them to explain cards and never changes them.',
        'multiple': True, 'required': False,
    }
    args = manifest['server']['mcp_config']['args']
    assert args[args.index('--books') + 1] == '${user_config.books_folders}'
    assert args[args.index('--source-root') + 1] == '${user_config.lecture_folders}'
