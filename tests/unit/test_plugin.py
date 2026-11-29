"""The Claude plugin marketplace this repository doubles as."""
import json
from pathlib import Path
import tomllib

ROOT = Path(__file__).parents[2]
MARKETPLACE = json.loads((ROOT/'.claude-plugin'/'marketplace.json').read_text())


def manifest(source):
    return json.loads((ROOT/source/'.claude-plugin'/'plugin.json').read_text())


def test_every_listed_plugin_exists_and_has_the_skill():
    names = [entry['name'] for entry in MARKETPLACE['plugins']]
    assert names == ['ankiplusmcp', 'ankiplusmcp-skill']
    for entry in MARKETPLACE['plugins']:
        assert entry['source'].startswith('./')
        assert manifest(entry['source'])['name'] == entry['name']
        assert (ROOT/entry['source']/'skills'/'ankiplusmcp'/'SKILL.md').is_file()
        assert 'version' not in entry  # plugin.json carries it; both places is an error


def test_the_full_plugin_runs_this_project_with_uv():
    server = manifest('.')['mcpServers']['ankiplusmcp']
    args = server['args']
    assert server['command'] == 'uv'
    assert args[args.index('--project') + 1] == '${CLAUDE_PLUGIN_ROOT}'
    assert {'--frozen', '--no-editable'} <= set(args) and args[-2:] == ['ankiplusmcp', 'serve']
    assert args[args.index('--extra') + 1] in tomllib.loads((ROOT/'pyproject.toml').read_text())['project']['optional-dependencies']
    assert (ROOT/'uv.lock').is_file()
    assert server['env']['ANKIPLUSMCP_INSTALL'] == 'plugin'
    assert server['env']['UV_PROJECT_ENVIRONMENT'].startswith('${CLAUDE_PLUGIN_DATA}')


def test_user_config_options_are_optional_and_used():
    full = manifest('.')
    env = json.dumps(full['mcpServers'])
    for key, option in full['userConfig'].items():
        # Cowork drops a server whose referenced option has no default.
        assert 'default' in option and not option.get('required')
        assert '${user_config.%s}' % key in env


def test_the_skill_plugin_has_no_server():
    assert 'mcpServers' not in manifest('plugins/ankiplusmcp-skill')
    assert not (ROOT/'plugins'/'ankiplusmcp-skill'/'.mcp.json').exists()
