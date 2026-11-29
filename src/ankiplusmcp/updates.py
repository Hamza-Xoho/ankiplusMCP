"""Keep installs current without the student doing anything.

At start the server reads what it last learned about releases and, when a newer
one exists, tells the host in its instructions (Claude then mentions it once).
A background thread asks GitHub for the latest release at most every
CHECK_EVERY seconds; it never delays start and fails quietly offline.

Installs made by `npx ... init` update themselves: when a newer release appears
the server starts `ankiplusmcp update` as a detached process, which reruns the
recorded init command at the new version. Hosts switch to it on their next
start. Installs made with `init --pin`, the Claude Desktop extension (.mcpb),
the Claude plugin (which its host updates from the marketplace) and anything
else only get the notice. ANKIPLUSMCP_UPDATES=off turns all of this off.
"""
import importlib.metadata
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import threading
import time
import urllib.request

REPOSITORY = 'Hamza-Xoho/ankiplusMCP'
LATEST_URL = f'https://api.github.com/repos/{REPOSITORY}/releases/latest'
RELEASES_URL = f'https://github.com/{REPOSITORY}/releases/latest'
LATEST_REF = f'github:{REPOSITORY}#semver:x'
CHECK_EVERY = 12 * 3600
RUNNING_FOR = 3600  # an update still "running" after this long is assumed dead
UPDATE_TIMEOUT = 1800
STATE = 'update-state.json'


def disabled(env):
    return env.get('ANKIPLUSMCP_UPDATES', '').strip().lower() in {'0', 'off', 'false', 'no'}


def data_dir(env=os.environ, platform=sys.platform, home=None):
    """The launcher's data folder (install records, runtimes); the same rules as launcher/lib/runtime.mjs."""
    home = Path(home or Path.home())
    if platform == 'darwin':
        return home/'Library'/'Application Support'/'ankiplusmcp'
    if platform == 'win32':
        return Path(env.get('LOCALAPPDATA') or home/'AppData'/'Local')/'ankiplusmcp'
    return Path(env.get('XDG_DATA_HOME') or home/'.local'/'share')/'ankiplusmcp'


def parse_version(text):
    """'v0.3.2' -> (0, 3, 2); None for anything that is not plain numbers."""
    try:
        parts = tuple(int(p) for p in str(text).strip().lstrip('v').split('.'))
    except ValueError:
        return None
    return parts if len(parts) == 3 else None


def newer(candidate, current):
    a, b = parse_version(candidate), parse_version(current)
    return bool(a and b and a > b)


def read_json(path, default):
    try:
        data = json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return default
    return data if isinstance(data, type(default)) else default


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f'.{os.getpid()}.tmp')
    tmp.write_text(json.dumps(data, indent=2) + '\n')
    os.replace(tmp, path)


class Install:
    """What kind of install this process is, and what init recorded about it."""

    def __init__(self, kind, version, data, entries=()):
        self.kind, self.version, self.data, self.entries = kind, version, Path(data), list(entries)

    @classmethod
    def detect(cls, env=os.environ, prefix=None, version=None, data=None):
        version = version or importlib.metadata.version('ankiplusmcp')
        data = Path(data) if data else data_dir(env)
        if env.get('ANKIPLUSMCP_INSTALL') in ('mcpb', 'plugin'):
            return cls(env['ANKIPLUSMCP_INSTALL'], version, data)
        prefix = Path(prefix or sys.prefix)
        runtimes = data/'runtime'
        if prefix.parent != runtimes:
            return cls('other', version, data)
        manifest = read_json(data/'install-manifest.json', {})
        installs = manifest.get('installs') if isinstance(manifest.get('installs'), list) else []
        mine = [entry for entry in installs if isinstance(entry, dict) and any(
            isinstance(done, dict) and done.get('kind') == 'runtime' and Path(str(done.get('dir'))) == prefix
            for done in entry.get('changes', []))]
        return cls('init', version, data, mine)

    @property
    def auto(self):
        """Every install that runs this copy updates itself, unless one was pinned or has no launcher recorded."""
        return self.kind == 'init' and bool(self.entries) and all(
            entry.get('autoUpdate') is True and (entry.get('launcher') or {}).get('npx') for entry in self.entries)

    def rerun_command(self):
        """The command a student runs to update by hand."""
        entry = self.entries[0] if self.entries else {}
        args = (entry.get('launcher') or {}).get('args') or ['--host', 'claude-code', '--source-root', 'YOUR_LECTURE_FOLDER']
        return shlex.join(['npx', '-y', LATEST_REF, 'init', *args, '--yes'])


def notice(install, state):
    """One paragraph for the host's instructions, or None when nothing needs saying."""
    latest = (state.get('latest') or {})
    version, url = latest.get('version'), latest.get('url') or RELEASES_URL
    update = state.get('update') or {}
    if not newer(version, install.version):
        return None
    head = f'AnkiPlus {version} is available (this server is {install.version}). '
    if install.kind == 'init' and install.auto:
        if update.get('to') == version and update.get('status') == 'done':
            return head + 'It is already installed and takes effect when the user restarts Claude; mention that once if it matters.'
        if update.get('to') == version and update.get('status') == 'failed':
            return (head + 'The automatic update failed. Once, at a natural break, tell the user they can update by running '
                    f'this in a terminal and then restarting Claude: {install.rerun_command()}')
        return None  # it is installing in the background; nothing to say yet
    if install.kind == 'init':
        return (head + 'This install is pinned, so it does not update itself. Once, at a natural break, tell the user they can '
                f'update by running this in a terminal and then restarting Claude: {install.rerun_command()}')
    if install.kind == 'plugin':
        return (head + 'Once, at a natural break, tell the user: in Claude Code run /plugin marketplace update ankiplusmcp '
                'and then /reload-plugins (or restart Claude Code). To get updates automatically, open /plugin, choose '
                'Marketplaces, select ankiplusmcp and turn on auto-update.')
    if install.kind == 'mcpb':
        return (head + f'Once, at a natural break, tell the user: download ankiplusmcp-{version}.mcpb from {url}, '
                'drag it into Claude Desktop (Settings, Extensions) and install it over the old one, then quit and reopen Claude Desktop.')
    return head + f'Once, at a natural break, tell the user that a newer version is available: {url}'


def fetch_latest(version, timeout=5):
    """{'version', 'url'} of the latest GitHub release."""
    request = urllib.request.Request(LATEST_URL, headers={
        'Accept': 'application/vnd.github+json', 'User-Agent': f'ankiplusmcp/{version}'})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        data = json.load(response)
    tag = str(data.get('tag_name', ''))
    if not parse_version(tag):
        raise ValueError(f'unexpected release tag {tag!r}')
    return {'version': tag.lstrip('v'), 'url': data.get('html_url') or RELEASES_URL}


def spawn_update(version, install):
    """Start `ankiplusmcp update --to VERSION` detached, so it outlives this server and never touches its stdio."""
    install.data.mkdir(parents=True, exist_ok=True)
    log = open(install.data/'update.log', 'a')
    try:
        subprocess.Popen([sys.executable, '-m', 'ankiplusmcp', 'update', '--to', version],
                         stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
    finally:
        log.close()


def refresh(install, now=time.time, fetch=fetch_latest, spawn=spawn_update):
    """Check for a release if the last check is stale, and start a self-update when one is due. Never raises."""
    path = install.data/STATE
    try:
        state = read_json(path, {})
        if now() - float(state.get('checked_at') or 0) >= CHECK_EVERY:
            try:
                state['latest'] = fetch(install.version)
            except Exception as exc:  # offline, rate limited, GitHub down: try again next time
                state['last_error'] = str(exc)[:300]
            state['checked_at'] = now()
            write_json(path, state)
        latest = (state.get('latest') or {}).get('version')
        update = state.get('update') or {}
        running = update.get('status') == 'running' and now() - float(update.get('at') or 0) < RUNNING_FOR
        tried = update.get('to') == latest and (update.get('status') == 'done' or (
            update.get('status') == 'failed' and now() - float(update.get('at') or 0) < CHECK_EVERY))
        if install.auto and newer(latest, install.version) and not running and not tried:
            state['update'] = {'to': latest, 'status': 'running', 'at': now()}
            write_json(path, state)
            spawn(latest, install)
    except Exception:
        pass


def startup(env=os.environ, install=None, start_thread=True):
    """Notice for the host's instructions (from what is already known), then refresh in the background."""
    if disabled(env):
        return None
    try:
        install = install or Install.detect(env)
        text = notice(install, read_json(install.data/STATE, {}))
    except Exception:
        return None
    if start_thread:
        threading.Thread(target=refresh, args=(install,), name='ankiplusmcp-update-check', daemon=True).start()
    return text


def status(env=os.environ):
    """What capabilities reports about updates."""
    if disabled(env):
        return {'checks': 'off'}
    try:
        install = Install.detect(env)
    except Exception:
        return {'checks': 'unknown'}
    state = read_json(install.data/STATE, {})
    latest = (state.get('latest') or {}).get('version')
    return {'install': install.kind, 'auto_update': install.auto, 'latest': latest,
            'update_available': newer(latest, install.version), 'self_update': state.get('update'),
            'notice': notice(install, state)}


def run_update(to, install=None, run=subprocess.run, now=time.time, out=sys.stderr):
    """Rerun each auto-updating init install at version `to`. Returns an exit code."""
    install = install or Install.detect()
    path = install.data/STATE
    failures = []
    for entry in install.entries if install.auto else []:
        launcher = entry['launcher']
        npx = launcher['npx']
        env = dict(os.environ)
        env['PATH'] = os.pathsep.join([str(Path(npx).parent), env.get('PATH', '')])
        if launcher.get('uv') and Path(launcher['uv']).exists():
            env['ANKIPLUSMCP_UV'] = launcher['uv']
        env['ANKIPLUSMCP_UPDATES'] = 'off'  # the new copy's warm-up must not start another update
        argv = [npx, '-y', f'github:{REPOSITORY}#v{to}', 'init', *launcher['args'], '--yes', '--no-warmup']
        print(f'[{time.strftime("%Y-%m-%d %H:%M:%S")}] {shlex.join(argv)}', file=out, flush=True)
        try:
            result = run(argv, cwd=entry.get('cwd') or str(Path.home()), env=env, stdin=subprocess.DEVNULL,
                         timeout=UPDATE_TIMEOUT)
            code = result.returncode
        except (OSError, subprocess.SubprocessError) as exc:
            print(f'  failed to run: {exc}', file=out, flush=True)
            code = -1
        if code != 0:
            failures.append(f'{entry.get("host")}: exit {code}')
    state = read_json(path, {})
    if not install.auto:
        state['update'] = {'to': to, 'status': 'failed', 'at': now(), 'detail': 'this install does not update itself'}
    else:
        state['update'] = {'to': to, 'status': 'failed' if failures else 'done', 'at': now(), 'detail': '; '.join(failures) or None}
    write_json(path, state)
    return 1 if failures or not install.auto else 0


def update_main(argv):
    import argparse
    parser = argparse.ArgumentParser(prog='ankiplusmcp update', description='Update installs made by `npx ... init` to the latest (or a given) release.')
    parser.add_argument('--to', default=None, help='Release version, for example 0.3.2. Defaults to the latest release.')
    args = parser.parse_args(argv)
    install = Install.detect()
    to = args.to or fetch_latest(install.version)['version']
    if not parse_version(to):
        parser.error(f'not a release version: {to}')
    return run_update(to, install)
