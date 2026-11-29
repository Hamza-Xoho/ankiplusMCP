import { test } from 'node:test';
import assert from 'node:assert/strict';
import { chmodSync, existsSync, mkdirSync, readFileSync, readdirSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { repoRoot, runCli, tempDir } from './helpers.mjs';
import { HOSTS } from '../lib/hosts.mjs';
import { dirHash, isOwnSkillCopy } from '../lib/init.mjs';
import { dataDir, pruneRuntimes, runtimeBin, runtimeDir } from '../lib/runtime.mjs';

const { version: VERSION } = JSON.parse(readFileSync(join(repoRoot, 'package.json'), 'utf8'));
const REF = `github:Hamza-Xoho/ankiplusMCP#v${VERSION}`;
/** The runtime init installs for a test home (the helpers set ANKIPLUSMCP_PY_SPEC=SPEC). */
const runtimeIn = (home) => runtimeDir({ env: { ANKIPLUSMCP_PY_SPEC: 'SPEC' }, homedir: home, platform: process.platform });
const binIn = (home) => runtimeBin(runtimeIn(home), process.platform);
const OTHER = { mcpServers: { other: { type: 'http', url: 'https://example.test/mcp' } } };
const read = (file) => JSON.parse(readFileSync(file, 'utf8'));
const backups = (dir) => readdirSync(dir).filter((name) => name.includes('.ankiplusmcp-backup-'));

/** A project folder holding a Claude Code .mcp.json; returns the paths a test needs. */
function project(content) {
  const cwd = tempDir(); const home = tempDir();
  const file = join(cwd, '.mcp.json');
  if (content !== undefined) writeFileSync(file, typeof content === 'string' ? content : JSON.stringify(content, null, 2) + '\n');
  return { cwd, home, file };
}
const init = (p, extra = [], env = {}) =>
  runCli(['init', '--host', 'claude-code', '--scope', 'project', '--no-warmup', ...extra], env, { cwd: p.cwd, home: p.home });

test('dry run shows the change and writes nothing', () => {
  const p = project();
  const r = init(p, ['--dry-run']);
  assert.equal(r.status, 0);
  assert.equal(existsSync(p.file), false);
  assert.match(r.stdout, /\.mcp\.json/);
  assert.match(r.stdout, /mcpServers\.ankiplusmcp/);
});

test('project scope writes the entry, keeps other servers and backs up', () => {
  const p = project(OTHER);
  const original = readFileSync(p.file, 'utf8');
  const r = init(p, ['--yes']);
  assert.equal(r.status, 0, r.stderr);
  const data = read(p.file);
  assert.deepEqual(data.mcpServers.other, OTHER.mcpServers.other);
  assert.equal(data.mcpServers.ankiplusmcp.command, binIn(p.home));
  assert.deepEqual(data.mcpServers.ankiplusmcp.args, ['serve']);
  assert.ok(existsSync(binIn(p.home)), 'the runtime was installed');
  const kept = backups(p.cwd);
  assert.equal(kept.length, 1);
  assert.equal(readFileSync(join(p.cwd, kept[0]), 'utf8'), original);
});

test('source root with spaces is one array element', () => {
  const p = project(OTHER);
  const lectures = join(tempDir(), 'My Drive', 'Lectures'); mkdirSync(lectures, { recursive: true });
  init(p, ['--yes', '--source-root', lectures, '--profile', 'coldrecall']);
  const args = read(p.file).mcpServers.ankiplusmcp.args;
  assert.equal(args[args.indexOf('--source-root') + 1], lectures);
  assert.equal(args[args.indexOf('--profile') + 1], 'coldrecall');
});

test('second run changes nothing', () => {
  const p = project(OTHER);
  init(p, ['--yes']);
  const r = init(p, ['--yes', '--json']);
  assert.equal(r.status, 0);
  assert.ok(JSON.parse(r.stdout).changes.every((change) => change.status === 'unchanged'));
  assert.equal(backups(p.cwd).length, 1);
});

test('existing different entry is refused without force', () => {
  const mine = { mcpServers: { ankiplusmcp: { command: '/my/own/ankiplusmcp', args: [] } } };
  const p = project(mine);
  const before = readFileSync(p.file, 'utf8');
  assert.equal(init(p, ['--yes']).status, 3);
  assert.equal(readFileSync(p.file, 'utf8'), before);
  assert.equal(init(p, ['--yes', '--force']).status, 0);
  assert.equal(read(p.file).mcpServers.ankiplusmcp.command, binIn(p.home));
});

test('an entry an earlier init wrote is updated without --force', () => {
  const p = project(OTHER);
  assert.equal(init(p, ['--yes']).status, 0);
  const lectures = tempDir();
  const r = init(p, ['--yes', '--source-root', lectures]);
  assert.equal(r.status, 0, r.stdout + r.stderr);
  assert.deepEqual(read(p.file).mcpServers.ankiplusmcp.args, ['serve', '--source-root', lectures]);
});

test('a source root that is not a folder is refused, with a hint about doubled quotes', () => {
  const p = project(OTHER);
  const before = readFileSync(p.file, 'utf8');
  const lectures = tempDir();
  const r = init(p, ['--yes', '--source-root', `'${lectures}'`]);
  assert.equal(r.status, 2);
  assert.match(r.stderr, /is not a folder/);
  assert.match(r.stderr, /quote marks/);
  assert.equal(readFileSync(p.file, 'utf8'), before);
  assert.equal(existsSync(runtimeIn(p.home)), false);
});

test('a failed install changes no host config', () => {
  const p = project(OTHER);
  const before = readFileSync(p.file, 'utf8');
  const r = init(p, ['--yes'], { FAKE_UV_PIP_EXIT: '1' });
  assert.equal(r.status, 2);
  assert.match(r.stderr, /uv pip install exited with 1/);
  assert.equal(readFileSync(p.file, 'utf8'), before);
  assert.equal(existsSync(runtimeIn(p.home)), false);
});

test('init without uv says how to get it and changes nothing', () => {
  const p = project(OTHER);
  const before = readFileSync(p.file, 'utf8');
  const r = init(p, ['--yes'], { ANKIPLUSMCP_UV: '/nonexistent/uv' });
  assert.equal(r.status, 2);
  assert.match(r.stderr, /uv was not found/);
  assert.equal(readFileSync(p.file, 'utf8'), before);
});

test('claude desktop gets an absolute command, never a bare npx', () => {
  const home = tempDir();
  const config = process.platform === 'darwin' ? join(home, 'Library', 'Application Support', 'Claude') : join(home, '.config', 'Claude');
  mkdirSync(config, { recursive: true });
  mkdirSync(join(home, 'Lectures'));
  const r = runCli(['init', '--host', 'claude-desktop', '--yes', '--no-warmup', '--source-root', '~/Lectures'], {}, { home, cwd: home });
  assert.equal(r.status, 0, r.stdout + r.stderr);
  const entry = read(join(config, 'claude_desktop_config.json')).mcpServers.ankiplusmcp;
  assert.equal(entry.command, binIn(home));
  assert.ok(entry.command.startsWith('/'));
  assert.deepEqual(entry.args, ['serve', '--source-root', join(home, 'Lectures')]);
});

test('non-JSON config is left alone and the snippet is offered', () => {
  const withComments = '{\n  // my servers\n  "mcpServers": {},\n}\n';
  const p = project(withComments);
  const r = init(p, ['--yes', '--json']);
  assert.equal(r.status, 3);
  assert.equal(readFileSync(p.file, 'utf8'), withComments);
  assert.match(JSON.parse(r.stdout).manual, /"ankiplusmcp"/);
});

test('no TTY without --yes exits 3 at once', () => {
  const p = project(OTHER);
  const before = readFileSync(p.file, 'utf8');
  const r = init(p);
  assert.equal(r.status, 3);
  assert.match(r.stderr, /--yes/);
  assert.equal(readFileSync(p.file, 'utf8'), before);
});

test('skill is installed and a differing copy is refused', () => {
  const p = project(OTHER);
  assert.equal(init(p, ['--yes']).status, 0);
  const installed = join(p.cwd, '.claude', 'skills', 'ankiplusmcp', 'SKILL.md');
  assert.equal(readFileSync(installed, 'utf8'), readFileSync(join(repoRoot, 'skills', 'ankiplusmcp', 'SKILL.md'), 'utf8'));
  const q = project(OTHER);
  mkdirSync(join(q.cwd, '.claude', 'skills', 'ankiplusmcp'), { recursive: true });
  writeFileSync(join(q.cwd, '.claude', 'skills', 'ankiplusmcp', 'SKILL.md'), 'my own edits\n');
  assert.equal(init(q, ['--yes']).status, 3);
  assert.equal(read(q.file).mcpServers.ankiplusmcp, undefined);
  assert.equal(init(q, ['--yes', '--force']).status, 0);
});

test("command hosts run the host's own command", () => {
  const home = tempDir(); const bin = join(home, 'bin'); mkdirSync(bin);
  const log = join(home, 'claude.log');
  writeFileSync(join(bin, 'claude'), `#!/bin/sh\nif [ "$2" = "get" ]; then exit 1; fi\nfor a in "$@"; do printf '%s\\n' "$a" >> "${log}"; done\n`);
  chmodSync(join(bin, 'claude'), 0o755);
  const r = runCli(['init', '--host', 'claude-code', '--scope', 'user', '--yes', '--no-warmup'], { PATH: `${bin}:${process.env.PATH}` }, { home, cwd: home });
  assert.equal(r.status, 0, r.stderr);
  assert.deepEqual(readFileSync(log, 'utf8').trim().split('\n'),
    ['mcp', 'add', '--scope', 'user', '--transport', 'stdio', 'ankiplusmcp', '--', binIn(home), 'serve']);
});

test('uninstall restores the original', () => {
  const p = project(OTHER);
  init(p, ['--yes']);
  const r = runCli(['uninstall', '--yes'], {}, { cwd: p.cwd, home: p.home });
  assert.equal(r.status, 0, r.stderr);
  assert.deepEqual(read(p.file), OTHER);
  assert.equal(existsSync(join(p.cwd, '.claude', 'skills', 'ankiplusmcp')), false);
  assert.equal(existsSync(runtimeIn(p.home)), false);
});

test('uninstalling one host keeps the runtime another host still uses', () => {
  const p = project(OTHER);
  init(p, ['--yes']);
  const config = process.platform === 'darwin' ? join(p.home, 'Library', 'Application Support', 'Claude') : join(p.home, '.config', 'Claude');
  mkdirSync(config, { recursive: true });
  assert.equal(runCli(['init', '--host', 'claude-desktop', '--yes', '--no-warmup'], {}, { cwd: p.cwd, home: p.home }).status, 0);
  const r = runCli(['uninstall', '--yes', '--host', 'claude-code'], {}, { cwd: p.cwd, home: p.home });
  assert.equal(r.status, 0, r.stderr);
  assert.match(r.stdout, /kept \(another host uses it\)/);
  assert.ok(existsSync(binIn(p.home)));
  assert.equal(runCli(['uninstall', '--yes'], {}, { cwd: p.cwd, home: p.home }).status, 0);
  assert.equal(existsSync(runtimeIn(p.home)), false);
});

test('print emits only the snippet', () => {
  const p = project();
  const r = runCli(['init', '--print', '--source-root', '/a'], {}, { cwd: p.cwd, home: p.home });
  assert.equal(r.status, 0);
  const entry = JSON.parse(r.stdout).mcpServers.ankiplusmcp;
  assert.equal(entry.command, 'npx');
  assert.deepEqual(entry.args, ['-y', REF, 'serve', '--source-root', '/a']);
  assert.equal(existsSync(p.file), false);
});

test('claude-desktop config path follows the platform', () => {
  const entry = { command: '/bin/ankiplusmcp', args: [] };
  const mac = HOSTS['claude-desktop'].plan({ scope: 'user', entry, homedir: '/h', platform: 'darwin', env: {}, cwd: '/c' });
  const linux = HOSTS['claude-desktop'].plan({ scope: 'user', entry, homedir: '/h', platform: 'linux', env: {}, cwd: '/c' });
  const windows = HOSTS['claude-desktop'].plan({ scope: 'user', entry, homedir: '/h', platform: 'win32', env: { APPDATA: '/h/AppData/Roaming' }, cwd: '/c' });
  assert.equal(mac.file, '/h/Library/Application Support/Claude/claude_desktop_config.json');
  assert.equal(linux.file, '/h/.config/Claude/claude_desktop_config.json');
  assert.equal(windows.file, join('/h/AppData/Roaming', 'Claude', 'claude_desktop_config.json'));
  assert.deepEqual(mac.keyPath, ['mcpServers', 'ankiplusmcp']);
});

test('opencode entry is a local command array under mcp.servers', () => {
  const change = HOSTS.opencode.plan({ scope: 'user', entry: { command: 'npx', args: ['-y', REF, 'serve'] }, homedir: '/h', platform: 'linux', env: {}, cwd: '/c' });
  assert.equal(change.file, '/h/.config/opencode/opencode.json');
  assert.deepEqual(change.keyPath, ['mcp', 'servers', 'ankiplusmcp']);
  assert.deepEqual(change.value, { type: 'local', command: ['npx', '-y', REF, 'serve'], enabled: true });
});

test('hermes is a manual step with a YAML snippet', () => {
  const home = tempDir();
  const r = runCli(['init', '--host', 'hermes', '--yes', '--no-warmup', '--json'], {}, { home, cwd: home });
  assert.equal(r.status, 3);
  assert.match(JSON.parse(r.stdout).manual, /mcp_servers:\n  ankiplusmcp:\n    command: ".*\/bin\/ankiplusmcp"/);
});

const manifestIn = (home) => read(join(dataDir({ env: {}, homedir: home, platform: process.platform }), 'install-manifest.json'));

test('init records how to update itself: the same flags, npx beside node, and uv', () => {
  const p = project(OTHER);
  const lectures = join(tempDir(), 'My Drive'); mkdirSync(lectures);
  const r = init(p, ['--yes', '--source-root', lectures]);
  assert.equal(r.status, 0, r.stderr);
  const [entry] = manifestIn(p.home).installs;
  assert.equal(entry.autoUpdate, true);
  assert.deepEqual(entry.launcher.args, ['--host', 'claude-code', '--scope', 'project', '--source-root', lectures]);
  assert.equal(entry.launcher.uv, join(repoRoot, 'launcher', 'test', 'fixtures', 'fake-uv'));
  const npx = join(dirname(process.execPath), process.platform === 'win32' ? 'npx.cmd' : 'npx');
  assert.equal(entry.launcher.npx, existsSync(npx) ? npx : null);
  if (entry.launcher.npx) assert.match(r.stdout, /updates itself/);
});

test('--pin turns self-updates off, also on a rerun that changes nothing else', () => {
  const p = project(OTHER);
  assert.equal(init(p, ['--yes']).status, 0);
  assert.equal(manifestIn(p.home).installs[0].autoUpdate, true);
  const r = init(p, ['--yes', '--pin']);
  assert.equal(r.status, 0, r.stderr);
  assert.match(r.stdout, /nothing to change/);
  assert.match(r.stdout, /Pinned to/);
  assert.equal(manifestIn(p.home).installs[0].autoUpdate, false);
  init(p, ['--yes']);
  assert.equal(manifestIn(p.home).installs[0].autoUpdate, true);
});

test('pruning keeps runtimes in use and the newest two releases, and never development ones', () => {
  const home = tempDir();
  const io = { env: {}, homedir: home, platform: process.platform };
  const root = join(dataDir(io), 'runtime');
  for (const name of ['0.3.1', '0.3.2', '0.3.10', '0.2.0', 'dev-abc']) mkdirSync(join(root, name), { recursive: true });
  const removed = pruneRuntimes(io, [join(root, '0.2.0')]);
  assert.deepEqual(removed, [join(root, '0.3.1')]);
  assert.deepEqual(readdirSync(root).sort(), ['0.2.0', '0.3.10', '0.3.2', 'dev-abc']);
});

test('a skill copy any release installed is replaced without --force, and the old one is kept outside the skills folder', () => {
  const p = project(OTHER);
  const skill = join(p.cwd, '.claude', 'skills', 'ankiplusmcp');
  mkdirSync(skill, { recursive: true });
  writeFileSync(join(skill, 'SKILL.md'), 'an older release\n');
  writeFileSync(join(skill, '.DS_Store'), 'finder');
  const released = new Set([dirHash(skill)]);
  assert.equal(isOwnSkillCopy(skill, undefined, released), true);
  assert.equal(isOwnSkillCopy(skill, { kind: 'skill', to: skill }, new Set()), false); // a record without a hash proves nothing
  writeFileSync(join(skill, 'SKILL.md'), 'my own edits\n');
  assert.equal(isOwnSkillCopy(skill, undefined, released), false);
});

test('--force keeps the replaced skill outside the skills folder, so the host sees one skill', () => {
  const p = project(OTHER);
  const skills = join(p.cwd, '.claude', 'skills');
  mkdirSync(join(skills, 'ankiplusmcp'), { recursive: true });
  writeFileSync(join(skills, 'ankiplusmcp', 'SKILL.md'), 'my own edits\n');
  assert.equal(init(p, ['--yes', '--force']).status, 0);
  assert.deepEqual(readdirSync(skills), ['ankiplusmcp']);
  const backups = join(dataDir({ env: {}, homedir: p.home, platform: process.platform }), 'skill-backups');
  const [stamp] = readdirSync(backups);
  assert.equal(readFileSync(join(backups, stamp, 'ankiplusmcp', 'SKILL.md'), 'utf8'), 'my own edits\n');
});

test('released-skills.json holds one skill hash per release', () => {
  const known = JSON.parse(readFileSync(join(repoRoot, 'launcher', 'lib', 'released-skills.json'), 'utf8'));
  assert.ok(Object.keys(known).length > 0);
  for (const [version, hash] of Object.entries(known)) {
    assert.match(version, /^\d+\.\d+\.\d+$/);
    assert.match(hash, /^[0-9a-f]{64}$/);
  }
});

test('--books is written as an absolute folder and repeats', () => {
  const home = tempDir();
  const books = join(home, 'Books'); mkdirSync(books);
  const more = join(home, 'More'); mkdirSync(more);
  const r = runCli(['init', '--host', 'claude-desktop', '--yes', '--no-warmup', '--books', '~/Books', '--books', more], {}, { home, cwd: home });
  assert.equal(r.status, 0, r.stderr);
  const config = process.platform === 'darwin' ? join(home, 'Library', 'Application Support', 'Claude') : join(home, '.config', 'Claude');
  assert.deepEqual(read(join(config, 'claude_desktop_config.json')).mcpServers.ankiplusmcp.args, ['serve', '--books', books, '--books', more]);
});

test('--books that is not a folder is refused like --source-root', () => {
  const p = project();
  const r = init(p, ['--yes', '--books', join(p.home, 'nope')]);
  assert.equal(r.status, 2);
  assert.match(r.stderr, /--books .* is not a folder/);
  assert.equal(existsSync(p.file), false);
});

test('uninstall lists and removes the library LaunchAgent on macOS only', async () => {
  const { uninstallMain } = await import('../lib/init.mjs');
  const p = project(OTHER);
  init(p, ['--yes']);
  const plist = join(p.home, 'Library', 'LaunchAgents', 'com.ankiplusmcp.library.plist');
  mkdirSync(dirname(plist), { recursive: true });
  writeFileSync(plist, '<plist/>');
  const sandbox = (platform, calls, out) => ({
    env: { ANKIPLUSMCP_PY_SPEC: 'SPEC' }, homedir: p.home, cwd: p.cwd, platform, uid: 501, isTTY: false,
    out: (t) => out.push(t), err: () => {}, exec: (argv) => { calls.push(argv); return { status: 0 }; },
  });
  // Dry run on macOS: listed, nothing run, nothing removed.
  let calls = []; let out = [];
  assert.equal(await uninstallMain(['--dry-run'], sandbox('darwin', calls, out)), 0);
  assert.match(out.join(''), /launchctl bootout gui\/501\/com\.ankiplusmcp\.library/);
  assert.deepEqual(calls, []);
  assert.ok(existsSync(plist));
  // Another platform never looks at it.
  out = [];
  assert.equal(await uninstallMain(['--dry-run'], sandbox('linux', calls, out)), 0);
  assert.doesNotMatch(out.join(''), /LaunchAgent|launchctl/);
  // Real run on macOS: bootout through the injected exec, then the plist goes.
  calls = []; out = [];
  assert.equal(await uninstallMain(['--yes'], sandbox('darwin', calls, out)), 0);
  assert.deepEqual(calls, [['launchctl', 'bootout', 'gui/501/com.ankiplusmcp.library']]);
  assert.equal(existsSync(plist), false);
});
