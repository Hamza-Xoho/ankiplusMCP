import json
from pathlib import Path
import subprocess
from types import SimpleNamespace

from ankiplusmcp import updates
from ankiplusmcp.updates import Install


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))


def init_install(tmp_path, auto=True, npx='/opt/node/bin/npx', version='0.3.2'):
    """An `init` install whose runtime is tmp/data/runtime/<version>."""
    data = tmp_path/'data'
    prefix = data/'runtime'/version
    entry = {'host': 'claude-code', 'scope': 'user', 'cwd': None, 'version': version, 'autoUpdate': auto,
             'launcher': {'npx': npx, 'uv': None, 'args': ['--host', 'claude-code', '--scope', 'user', '--source-root', '/My Drive/BMC']},
             'changes': [{'kind': 'runtime', 'dir': str(prefix)}, {'kind': 'command', 'argv': ['claude']}]}
    write(data/'install-manifest.json', {'installs': [entry]})
    return Install.detect({}, prefix=prefix, version=version, data=data)


def test_versions_compare_numerically():
    assert updates.parse_version('v0.3.10') == (0, 3, 10)
    assert updates.parse_version('0.4.0-rc1') is None
    assert updates.newer('0.3.10', '0.3.9') and not updates.newer('0.3.2', '0.3.2')
    assert not updates.newer(None, '0.3.2')


def test_detects_what_kind_of_install_this_is(tmp_path):
    assert init_install(tmp_path).kind == 'init'
    assert init_install(tmp_path).auto
    assert not init_install(tmp_path, auto=False).auto
    assert not init_install(tmp_path, npx=None).auto
    assert Install.detect({'ANKIPLUSMCP_INSTALL': 'mcpb'}, version='0.3.2', data=tmp_path).kind == 'mcpb'
    assert Install.detect({}, prefix=tmp_path/'venv', version='0.3.2', data=tmp_path).kind == 'other'


def test_data_dir_matches_the_launcher():
    assert updates.data_dir({}, 'darwin', '/Users/user') == Path('/Users/user/Library/Application Support/ankiplusmcp')
    assert updates.data_dir({'XDG_DATA_HOME': '/x'}, 'linux', '/h') == Path('/x/ankiplusmcp')
    assert updates.data_dir({'LOCALAPPDATA': 'C:/L'}, 'win32', '/h') == Path('C:/L/ankiplusmcp')


def test_notices_say_how_each_kind_of_install_updates(tmp_path):
    state = {'latest': {'version': '0.4.0', 'url': 'https://example.test/r'}}
    assert updates.notice(init_install(tmp_path), {'latest': {'version': '0.3.2'}}) is None
    assert updates.notice(init_install(tmp_path), state) is None  # updating itself in the background
    done = updates.notice(init_install(tmp_path), {**state, 'update': {'to': '0.4.0', 'status': 'done'}})
    assert 'restarts Claude' in done
    failed = updates.notice(init_install(tmp_path), {**state, 'update': {'to': '0.4.0', 'status': 'failed'}})
    assert "npx -y 'github:Hamza-Xoho/ankiplusMCP#semver:x' init --host claude-code --scope user --source-root" in failed
    assert "'/My Drive/BMC'" in failed
    pinned = updates.notice(init_install(tmp_path, auto=False), state)
    assert 'pinned' in pinned and 'semver:x' in pinned
    desktop = updates.notice(Install('mcpb', '0.3.2', tmp_path), state)
    assert 'ankiplusmcp-0.4.0.mcpb' in desktop and 'https://example.test/r' in desktop


def test_refresh_checks_at_most_every_twelve_hours_and_survives_offline(tmp_path):
    install = init_install(tmp_path, auto=False)
    calls = []
    def fetch(version):
        calls.append(version)
        raise OSError('offline')
    updates.refresh(install, now=lambda: 1_000_000, fetch=fetch)
    updates.refresh(install, now=lambda: 1_000_000 + 3600, fetch=fetch)
    assert calls == ['0.3.2']
    state = json.loads((install.data/updates.STATE).read_text())
    assert state['last_error'] == 'offline' and 'latest' not in state
    updates.refresh(install, now=lambda: 1_000_000 + updates.CHECK_EVERY, fetch=fetch)
    assert len(calls) == 2


def test_refresh_starts_one_self_update_per_release(tmp_path):
    install = init_install(tmp_path)
    spawned = []
    fetch = lambda version: {'version': '0.4.0', 'url': 'u'}
    spawn = lambda version, inst: spawned.append(version)
    t = 1_000_000_000
    updates.refresh(install, now=lambda: t, fetch=fetch, spawn=spawn)
    updates.refresh(install, now=lambda: t + 100, fetch=fetch, spawn=spawn)  # still running
    assert spawned == ['0.4.0']
    state = json.loads((install.data/updates.STATE).read_text())
    state['update']['status'] = 'done'
    write(install.data/updates.STATE, state)
    updates.refresh(install, now=lambda: t + 10 * updates.CHECK_EVERY, fetch=fetch, spawn=spawn)
    assert spawned == ['0.4.0']


def test_pinned_installs_never_update_themselves(tmp_path):
    spawned = []
    updates.refresh(init_install(tmp_path, auto=False), now=lambda: 1_000_000_000,
                    fetch=lambda v: {'version': '0.4.0', 'url': 'u'}, spawn=lambda *a: spawned.append(a))
    assert spawned == []


def test_run_update_reruns_the_recorded_init_at_the_new_release(tmp_path):
    install = init_install(tmp_path)
    seen = []
    def run(argv, **kw):
        seen.append((argv, kw))
        return SimpleNamespace(returncode=0)
    assert updates.run_update('0.4.0', install, run=run, now=lambda: 5, out=open(tmp_path/'log', 'w')) == 0
    argv, kw = seen[0]
    assert argv == ['/opt/node/bin/npx', '-y', 'github:Hamza-Xoho/ankiplusMCP#v0.4.0', 'init',
                    '--host', 'claude-code', '--scope', 'user', '--source-root', '/My Drive/BMC', '--yes', '--no-warmup']
    assert kw['env']['PATH'].startswith('/opt/node/bin') and kw['env']['ANKIPLUSMCP_UPDATES'] == 'off'
    assert kw['stdin'] is subprocess.DEVNULL
    state = json.loads((install.data/updates.STATE).read_text())
    assert state['update'] == {'to': '0.4.0', 'status': 'done', 'at': 5, 'detail': None}


def test_run_update_records_a_failure(tmp_path):
    install = init_install(tmp_path)
    code = updates.run_update('0.4.0', install, run=lambda argv, **kw: SimpleNamespace(returncode=2),
                              now=lambda: 5, out=open(tmp_path/'log', 'w'))
    assert code == 1
    assert json.loads((install.data/updates.STATE).read_text())['update']['status'] == 'failed'


def test_startup_reads_the_cache_and_can_be_turned_off(tmp_path):
    install = init_install(tmp_path, auto=False)
    write(install.data/updates.STATE, {'latest': {'version': '0.9.0', 'url': 'u'}})
    assert '0.9.0' in updates.startup({}, install=install, start_thread=False)
    assert updates.startup({'ANKIPLUSMCP_UPDATES': 'off'}, install=install, start_thread=False) is None


def test_a_plugin_install_is_told_how_its_host_updates_it(tmp_path):
    install = Install.detect({'ANKIPLUSMCP_INSTALL': 'plugin'}, version='0.3.2', data=tmp_path)
    assert install.kind == 'plugin' and not install.auto
    text = updates.notice(install, {'latest': {'version': '0.4.0', 'url': 'https://example.test/r'}})
    assert '/plugin marketplace update ankiplusmcp' in text and 'npx' not in text
