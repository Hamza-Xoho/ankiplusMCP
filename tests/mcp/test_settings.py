import os
from pathlib import Path
import pytest
from ankiplusmcp import settings
from ankiplusmcp.store import Store, DomainError


def test_workspace_default_is_not_cwd(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    root = settings.default_workspace_root()
    assert root.name == 'workspaces' and 'ankiplusmcp' in root.parts and tmp_path not in root.parents


def test_flags_beat_env_and_empty_entries_are_dropped(tmp_path):
    env = {'ANKIPLUS_SOURCE_ROOTS': os.pathsep.join(['', str(tmp_path), ''])}
    assert settings.configured_source_roots(['/a b'], env) == ([Path('/a b')], 'flags')
    assert settings.configured_source_roots(None, env) == ([tmp_path], 'env')
    assert settings.configured_source_roots(None, {}) is None


def test_cwd_is_refused_at_root_and_home(tmp_path):
    assert settings.safe_cwd_root(Path('/'), tmp_path) is None
    assert settings.safe_cwd_root(tmp_path, tmp_path) is None
    assert settings.safe_cwd_root(tmp_path/'proj', tmp_path) == tmp_path/'proj'


def test_no_roots_gives_source_error_naming_the_flag(tmp_path):
    store = Store(tmp_path/'w', None); store.set_source_roots([], 'none')
    f = tmp_path/'a.txt'; f.write_text('x')
    with pytest.raises(DomainError) as e: store.source(str(f))
    assert e.value.code == 'SOURCE' and '--source-root' in e.value.remedy


def test_load_browser(tmp_path, monkeypatch):
    import pytest
    from ankiplusmcp import settings
    monkeypatch.setattr(settings, 'default_config_path', lambda: tmp_path/'absent.toml')  # never the real user's file
    assert settings.load_browser(None, None, {}) == 'auto'
    cfg = tmp_path/'c.toml'; cfg.write_text('browser = "chrome"\n')
    assert settings.load_browser(None, cfg, {}) == 'chrome'
    assert settings.load_browser('chromium', cfg, {}) == 'chromium'
    exe = tmp_path/'chrome'; exe.write_text('')
    assert settings.load_browser(str(exe), None, {}) == str(exe)
    for bad in ('firefox', 'relative/chrome', str(tmp_path/'missing')):
        with pytest.raises(ValueError): settings.load_browser(bad, None, {})
    assert settings.load_profile(None, cfg, {}).name == 'default'   # the key is accepted


def test_tool_path_adds_missing_package_manager_folders():
    from ankiplusmcp import settings
    env = {'PATH': '/usr/bin:/bin'}
    added = settings.extend_tool_path(env, 'darwin', exists=lambda d: d in {'/opt/homebrew/bin', '/usr/local/bin'})
    assert added == ['/opt/homebrew/bin', '/usr/local/bin']
    assert env['PATH'] == '/usr/bin:/bin:/opt/homebrew/bin:/usr/local/bin'
    assert settings.extend_tool_path(env, 'darwin', exists=lambda d: True) == ['/opt/local/bin']
    assert settings.extend_tool_path({'PATH': ''}, 'plan9') == []
