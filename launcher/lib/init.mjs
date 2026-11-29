// `init` installs a private copy of the server, registers it in an AI host and
// installs the skill; `uninstall` reverses exactly what `init` recorded. Every change is shown before it is
// made, nothing existing is replaced without --force, and with no terminal and
// no --yes the command stops at once instead of waiting for an answer.
import { createHash } from 'node:crypto';
import { cpSync, existsSync, mkdirSync, readFileSync, readdirSync, rmSync, statSync, unlinkSync, writeFileSync } from 'node:fs';
import { basename, dirname, join, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';
import { deleteAt, getAt, readStrictJson, sameValue, setAt, timestamp, writeWithBackup } from './configfile.mjs';
import { HOSTS, SERVER } from './hosts.mjs';
import { run } from './serve.mjs';
import { npxRef, VERSION } from './spec.mjs';
import { dataDir, installedRuntime, installRuntime, pruneRuntimes, runtimeBin, runtimeDir } from './runtime.mjs';
import { findUv, MISSING_UV } from './uv.mjs';

const SKILL_SOURCE = fileURLToPath(new URL('../../skills/ankiplusmcp', import.meta.url));
// The skill's dirHash in every release (scripts/release.py adds each new one), so a copy any release installed
// is recognised as ours even when the manifest has no hash for it (or no record at all).
const RELEASED_SKILLS = new Set(Object.values(JSON.parse(readFileSync(new URL('./released-skills.json', import.meta.url), 'utf8'))));
const VALUE_FLAGS = new Set(['--host', '--scope', '--workspace-root', '--profile']);
const INIT_SWITCHES = new Set(['--yes', '--dry-run', '--force', '--print', '--json', '--no-warmup', '--pin']);
const UNINSTALL_SWITCHES = new Set(['--yes', '--dry-run', '--json']);

class UsageError extends Error {}

function parse(argv, switches) {
  const flags = { sourceRoots: [], books: [] };
  for (let i = 0; i < argv.length; i += 1) {
    const arg = argv[i];
    if (switches.has(arg)) { flags[arg.slice(2)] = true; continue; }
    if (arg === '--source-root' || arg === '--books' || VALUE_FLAGS.has(arg)) {
      const value = argv[i += 1];
      if (value === undefined) throw new UsageError(`${arg} needs a value.`);
      if (arg === '--source-root') flags.sourceRoots.push(value);
      else if (arg === '--books') flags.books.push(value);
      else flags[arg.slice(2)] = value;
      continue;
    }
    throw new UsageError(`Unknown option ${arg}.`);
  }
  return flags;
}

/** Hosts start servers from their own directory, so paths written to config must be absolute. */
function absolute(path, io) {
  const expanded = path === '~' || path.startsWith('~/') ? join(io.homedir, path.slice(1)) : path;
  return resolve(io.cwd, expanded);
}

function serverFlags(flags, io) {
  const args = [];
  if (flags['workspace-root']) args.push('--workspace-root', absolute(flags['workspace-root'], io));
  for (const root of flags.sourceRoots) args.push('--source-root', absolute(root, io));
  for (const folder of flags.books) args.push('--books', absolute(folder, io));
  if (flags.profile) args.push('--profile', flags.profile);
  return args;
}

/** Hosts run the installed runtime by absolute path: no PATH lookup, no Node and no network at start. */
function serverEntry(flags, io) {
  return { command: runtimeBin(runtimeDir(io), io.platform), args: ['serve', ...serverFlags(flags, io)] };
}

/** --print gives a portable entry for hosts init does not know; it needs npx on the host's PATH. */
function portableEntry(flags, io) {
  return { command: 'npx', args: ['-y', npxRef(io.env), 'serve', ...serverFlags(flags, io)] };
}

/**
 * What the server needs to update this install by itself: rerun init at the new
 * release with the same flags. npx sits beside the node that runs us; without it
 * the install only gets a notice. --pin turns self-updates off.
 */
function launcherRecord(host, scope, flags, io) {
  const npx = io.execPath ? join(dirname(io.execPath), io.platform === 'win32' ? 'npx.cmd' : 'npx') : null;
  return {
    npx: npx && existsSync(npx) ? npx : null,
    uv: findUv(io.env, io.homedir),
    args: ['--host', host, '--scope', scope, ...serverFlags(flags, io)],
  };
}

function isDirectory(path) {
  try { return statSync(path).isDirectory(); } catch { return false; }
}

const manifestPath = (io) => join(dataDir(io), 'install-manifest.json');

function readManifest(io) {
  const read = readStrictJson(manifestPath(io));
  return read.ok && Array.isArray(read.data.installs) ? read.data : { installs: [] };
}

function writeManifest(io, manifest) {
  const file = manifestPath(io);
  if (manifest.installs.length === 0) { if (existsSync(file)) unlinkSync(file); return; }
  mkdirSync(dirname(file), { recursive: true });
  writeFileSync(file, JSON.stringify(manifest, null, 2) + '\n');
}

function files(dir, prefix = '') {
  return readdirSync(dir).sort().flatMap((name) => {
    const full = join(dir, name);
    return statSync(full).isDirectory() ? files(full, join(prefix, name)) : [join(prefix, name)];
  });
}

function sameDir(a, b) {
  const [left, right] = [files(a), files(b)];
  return sameValue(left, right) && left.every((name) => readFileSync(join(a, name)).equals(readFileSync(join(b, name))));
}

// Files a file manager drops into any folder it shows; they say nothing about whose copy a skill is.
const JUNK = new Set(['.DS_Store', 'Thumbs.db', 'desktop.ini']);

/** A digest of a folder's file names and contents, to recognise a skill copy init (or a release) installed. */
export function dirHash(dir) {
  const hash = createHash('sha256');
  for (const name of files(dir)) {
    if (JUNK.has(basename(name))) continue;
    hash.update(name.split(sep).join('/')).update('\0').update(readFileSync(join(dir, name))).update('\0');
  }
  return hash.digest('hex');
}

const nested = (keyPath, value) => keyPath.reduceRight((inner, key) => ({ [key]: inner }), value);
const target = (change) => ({
  json: () => `${change.file}  ${change.keyPath.join('.')}`,
  command: () => change.argv.join(' '),
  skill: () => change.to,
  runtime: () => change.dir,
  launchagent: () => change.argv.join(' '),
  manual: () => 'manual step',
}[change.kind]());

/** A skill copy is ours to replace when it is exactly what an earlier init or any release installed. */
export function isOwnSkillCopy(dir, earlier, released = RELEASED_SKILLS) {
  const hash = dirHash(dir);
  return released.has(hash) || Boolean(earlier?.to === dir && earlier.hash && earlier.hash === hash);
}

/** Decide what would happen to one change without doing it. What an earlier init recorded is ours to replace. */
function evaluate(change, { force, previous, io }) {
  const earlier = previous?.find((done) => done.kind === change.kind);
  if (change.kind === 'manual') return { status: 'manual', manual: change.text };
  if (change.kind === 'runtime') return installedRuntime(io) ? { status: 'unchanged' } : { status: 'planned' };
  if (change.kind === 'json') {
    const read = readStrictJson(change.file);
    if (!read.ok && read.reason === 'not-json') {
      return { status: 'refused', why: 'the file is not plain JSON, so it was left untouched',
        manual: `Add this to ${change.file} by hand:\n\n${JSON.stringify(nested(change.keyPath, change.value), null, 2)}\n` };
    }
    const current = read.ok ? getAt(read.data, change.keyPath) : undefined;
    if (current === undefined) return { status: 'planned' };
    if (sameValue(current, change.value)) return { status: 'unchanged' };
    if (force || (earlier?.file === change.file && sameValue(current, earlier.value))) return { status: 'planned', replaces: true };
    return { status: 'refused', why: `a different ${SERVER} entry already exists; --force replaces it (a backup is kept)` };
  }
  if (change.kind === 'command') {
    if (earlier && sameValue(earlier.argv, change.argv)) return { status: 'unchanged' };
    if (io.exec(change.exists).status !== 0) return { status: 'planned' };
    if (force || earlier) return { status: 'planned', replaces: true };
    return { status: 'refused', why: `the host already has an ${SERVER} server; --force replaces it` };
  }
  if (!existsSync(change.to)) return { status: 'planned' };
  if (sameDir(change.from, change.to)) return { status: 'unchanged' };
  if (force || isOwnSkillCopy(change.to, earlier)) return { status: 'planned', replaces: true };
  return { status: 'refused', why: `a different copy of the skill is already there; --force replaces it (the old copy is kept in ${skillBackups(io)})` };
}

const skillBackups = (io) => join(dataDir(io), 'skill-backups');

async function apply(change, verdict, io) {
  if (change.kind === 'runtime') {
    const uv = findUv(io.env, io.homedir);
    if (!uv) throw new Error('uv was not found.');
    io.err('Installing the AnkiPlus server (the first time downloads about 500 MB and can take a few minutes)...\n');
    const { dir } = await installRuntime(uv, io);
    return { kind: 'runtime', dir };
  }
  if (change.kind === 'json') {
    const read = readStrictJson(change.file);
    const data = read.ok ? read.data : {};
    setAt(data, change.keyPath, change.value);
    const backup = writeWithBackup(change.file, data);
    return { kind: 'json', file: change.file, keyPath: change.keyPath, value: change.value, backup, created: !read.ok };
  }
  if (change.kind === 'command') {
    if (verdict.replaces) io.exec(change.undo);
    const result = io.exec(change.argv);
    if (result.status !== 0) throw new Error(`${change.argv.slice(0, 3).join(' ')} exited with ${result.status}.`);
    return { kind: 'command', argv: change.argv, undo: change.undo };
  }
  let backup = null;
  if (existsSync(change.to)) {
    // Outside the skills folder: a copy kept beside the skill would show up in the host as a second skill.
    backup = join(skillBackups(io), timestamp(), basename(change.to));
    mkdirSync(dirname(backup), { recursive: true });
    cpSync(change.to, backup, { recursive: true });
    rmSync(change.to, { recursive: true });
  }
  mkdirSync(dirname(change.to), { recursive: true });
  cpSync(change.from, change.to, { recursive: true });
  return { kind: 'skill', to: change.to, backup, hash: dirHash(change.to) };
}

async function confirmed(question, flags, io) {
  if (flags.yes) return true;
  return ['y', 'yes'].includes((await io.ask(`${question} [y/N] `)).trim().toLowerCase());
}

/** Run the installed server's doctor once and report what is missing. */
async function warmUp(io, json) {
  const bin = runtimeBin(runtimeDir(io), io.platform);
  if (!existsSync(bin)) return { ok: false, reason: 'runtime not installed' };
  const result = await run(bin, ['doctor', '--json'], { captureStdout: true });
  let doctor = null;
  try { doctor = JSON.parse(result.stdout); } catch { /* it failed before reporting */ }
  if (!json && doctor) {
    for (const check of doctor.checks.filter((c) => c.status === 'missing')) {
      io.out(`  missing ${check.name}${check.required ? '' : ' (optional)'}: ${check.fix}\n`);
    }
  }
  return { ok: result.code === 0 || result.code === 1, doctor };
}

function chooseHost(flags, io) {
  if (flags.host) {
    if (!HOSTS[flags.host]) throw new UsageError(`Unknown host ${flags.host}. Choose one of: ${Object.keys(HOSTS).join(', ')}.`);
    return flags.host;
  }
  const found = Object.keys(HOSTS).filter((id) => HOSTS[id].detect(io));
  if (found.length === 1) return found[0];
  if (found.length === 0) throw new UsageError(`No supported host was found. Pass --host (${Object.keys(HOSTS).join(', ')}) or use --print.`);
  return { ambiguous: found };
}

export async function initMain(argv, io) {
  let flags; let host;
  try {
    flags = parse(argv, INIT_SWITCHES);
    if (flags.print) {
      io.out(JSON.stringify({ mcpServers: { [SERVER]: portableEntry(flags, io) } }, null, 2) + '\n');
      return 0;
    }
    host = chooseHost(flags, io);
  } catch (error) {
    if (!(error instanceof UsageError)) throw error;
    io.err(`ankiplusmcp init: ${error.message}\n`);
    return 2;
  }
  if (host.ambiguous) {
    io.err(`ankiplusmcp init: several hosts were found (${host.ambiguous.join(', ')}). Pass --host to choose one.\n`);
    return 3;
  }
  const adapter = HOSTS[host];
  const scope = flags.scope ?? 'user';
  if (!adapter.scopes.includes(scope)) {
    io.err(`ankiplusmcp init: ${adapter.label} supports --scope ${adapter.scopes.join(' or ')}.\n`);
    return 2;
  }
  if (!flags.yes && !flags['dry-run'] && !io.isTTY) {
    io.err('ankiplusmcp init: pass --yes to run without a prompt, or --dry-run to preview.\n');
    return 3;
  }

  const badRoot = [['--source-root', flags.sourceRoots], ['--books', flags.books]]
    .flatMap(([flag, given]) => given.map((root) => [flag, root, absolute(root, io)])).find(([, , path]) => !isDirectory(path));
  if (badRoot) {
    const [flag, given, path] = badRoot;
    const quotes = /^['"]|['"]$/.test(given) ? ' It still has quote marks in it: use one pair of double quotes around the path, not two.' : '';
    io.err(`ankiplusmcp init: ${flag} ${given} is not a folder (looked for ${path}).${quotes}\n`);
    return 2;
  }

  if (!findUv(io.env, io.homedir)) {
    io.err(MISSING_UV);
    return 2;
  }

  const context = { ...io, scope, entry: serverEntry(flags, io) };
  const hostChange = adapter.plan(context);
  const changes = [{ kind: 'runtime', dir: runtimeDir(io) }, hostChange];
  const skillTo = adapter.skillDir(context);
  if (skillTo && hostChange.kind !== 'manual') changes.push({ kind: 'skill', from: SKILL_SOURCE, to: skillTo });

  const manifest = readManifest(io);
  const sameInstall = (entry) => entry.host === host && entry.scope === scope && (scope !== 'project' || entry.cwd === io.cwd);
  const previous = manifest.installs.find(sameInstall)?.changes;
  const verdicts = changes.map((change) => evaluate(change, { force: flags.force, previous, io }));
  const report = changes.map((change, i) => ({ kind: change.kind, target: target(change), status: verdicts[i].status }));
  const manual = verdicts.find((verdict) => verdict.manual)?.manual ?? null;
  const say = (text) => { if (!flags.json) io.out(text); };
  const finish = (code, warmup = null) => {
    if (flags.json) io.out(JSON.stringify({ host, scope, changes: report, manual, warmup }) + '\n');
    return code;
  };

  say(`${adapter.label} (${scope} scope)\n`);
  changes.forEach((change, i) => {
    const verdict = verdicts[i];
    say(`  ${verdict.status.padEnd(9)} ${target(change)}${verdict.why ? `\n            ${verdict.why}` : ''}\n`);
  });
  if (manual) say(`\n${manual}`);
  if (verdicts.some((verdict) => verdict.status === 'refused' || verdict.status === 'manual')) {
    say('\nNothing was changed.\n');
    return finish(3);
  }
  if (flags['dry-run']) { say('\nDry run: nothing was changed.\n'); return finish(0); }

  const installMeta = { host, scope, cwd: scope === 'project' ? io.cwd : null, version: VERSION, autoUpdate: !flags.pin, launcher: launcherRecord(host, scope, flags, io) };
  const pending = changes.map((change, i) => [change, verdicts[i], i]).filter(([, verdict]) => verdict.status === 'planned');
  if (pending.length > 0) {
    if (!(await confirmed('Make these changes?', flags, io))) { say('Nothing was changed.\n'); return finish(1); }
    const records = (previous ?? []).filter((done) => !pending.some(([change]) => change.kind === done.kind));
    if (!records.some((done) => done.kind === 'runtime') && !pending.some(([change]) => change.kind === 'runtime')) {
      records.push({ kind: 'runtime', dir: runtimeDir(io) }); // installed by an earlier init of another host
    }
    try {
      for (const [change, verdict, index] of pending) {
        records.push(await apply(change, verdict, io));
        report[index].status = 'applied';
      }
    } catch (error) {
      io.err(`ankiplusmcp init: ${error.message}\n`);
      return finish(2);
    } finally {
      manifest.installs = [...manifest.installs.filter((entry) => !sameInstall(entry)), { ...installMeta, changes: records }];
      writeManifest(io, manifest);
    }
    pruneRuntimes(io, manifest.installs.flatMap((entry) => entry.changes.filter((done) => done.kind === 'runtime').map((done) => done.dir)));
    say('Done. Restart the host so it picks up the new server.\n');
  } else {
    const entry = manifest.installs.find(sameInstall);
    if (entry) { Object.assign(entry, installMeta); writeManifest(io, manifest); }
    say('Already set up; nothing to change.\n');
  }
  if (flags.pin) say(`Pinned to ${VERSION}: it will not update itself.\n`);
  else if (installMeta.launcher.npx) say('It updates itself when a new version is released.\n');
  else say('npx was not found next to node, so it will not update itself; run this command again to update.\n');
  return finish(0, flags['no-warmup'] ? null : await warmUp(io, flags.json));
}

function reverse(done, io, dryRun, keep) {
  if (done.kind === 'runtime') {
    if (keep.has(done.dir)) return 'kept (another host uses it)';
    if (!existsSync(done.dir)) return 'gone';
    if (dryRun) return 'planned';
    rmSync(done.dir, { recursive: true, force: true });
    return 'removed';
  }
  if (done.kind === 'json') {
    const read = readStrictJson(done.file);
    if (!read.ok) return 'gone';
    if (!sameValue(getAt(read.data, done.keyPath), done.value)) return 'kept (changed since install)';
    if (dryRun) return 'planned';
    deleteAt(read.data, done.keyPath);
    if (done.created && Object.keys(read.data).length === 0) unlinkSync(done.file); else writeWithBackup(done.file, read.data);
    return 'removed';
  }
  if (done.kind === 'launchagent') {
    if (dryRun) return 'planned';
    io.exec(done.argv); // not loaded is fine: the file is what matters
    rmSync(done.plist, { force: true });
    return 'removed';
  }
  if (done.kind === 'command') {
    if (dryRun) return 'planned';
    return io.exec(done.undo).status === 0 ? 'removed' : 'failed';
  }
  if (!existsSync(done.to)) return 'gone';
  if (!sameDir(SKILL_SOURCE, done.to) && !isOwnSkillCopy(done.to, done)) return 'kept (changed since install)';
  if (dryRun) return 'planned';
  rmSync(done.to, { recursive: true });
  return 'removed';
}

const LIBRARY_AGENT = 'com.ankiplusmcp.library';

/** The library helper's LaunchAgent (macOS only), when it is installed. */
function libraryAgent(io) {
  if (io.platform !== 'darwin') return null;
  const plist = join(io.homedir, 'Library', 'LaunchAgents', `${LIBRARY_AGENT}.plist`);
  if (!existsSync(plist)) return null;
  const uid = io.uid ?? process.getuid?.();
  return { kind: 'launchagent', plist, argv: ['launchctl', 'bootout', `gui/${uid}/${LIBRARY_AGENT}`] };
}

export async function uninstallMain(argv, io) {
  let flags;
  try { flags = parse(argv, UNINSTALL_SWITCHES); } catch (error) {
    if (!(error instanceof UsageError)) throw error;
    io.err(`ankiplusmcp uninstall: ${error.message}\n`);
    return 2;
  }
  const manifest = readManifest(io);
  const chosen = manifest.installs.filter((entry) => (!flags.host || entry.host === flags.host) && (!flags.scope || entry.scope === flags.scope));
  const say = (text) => { if (!flags.json) io.out(text); };
  // The helper outlives any one host, so it goes only with the last install.
  const agent = chosen.length === manifest.installs.length ? libraryAgent(io) : null;
  if (chosen.length === 0 && !agent) {
    say('Nothing installed by `ankiplusmcp init` was found.\n');
    if (flags.json) io.out(JSON.stringify({ changes: [] }) + '\n');
    return 0;
  }
  if (!flags.yes && !flags['dry-run'] && !io.isTTY) {
    io.err('ankiplusmcp uninstall: pass --yes to run without a prompt, or --dry-run to preview.\n');
    return 3;
  }
  if (!flags['dry-run'] && !(await confirmed(`Remove ${SERVER} from ${chosen.map((entry) => HOSTS[entry.host]?.label ?? entry.host).join(', ')}?`, flags, io))) {
    say('Nothing was changed.\n');
    return 1;
  }
  const report = [];
  const keep = new Set(manifest.installs.filter((entry) => !chosen.includes(entry))
    .flatMap((entry) => entry.changes.filter((done) => done.kind === 'runtime').map((done) => done.dir)));
  for (const entry of chosen) {
    // Remove the host entry and skill before the program they point at.
    const ordered = [...entry.changes.filter((done) => done.kind !== 'runtime'), ...entry.changes.filter((done) => done.kind === 'runtime')];
    for (const done of ordered) {
      const status = reverse(done, io, flags['dry-run'], keep);
      report.push({ host: entry.host, kind: done.kind, target: target({ ...done, argv: done.undo ?? done.argv }), status });
      say(`  ${status.padEnd(9)} ${report.at(-1).target}\n`);
    }
  }
  if (agent) {
    const status = reverse(agent, io, flags['dry-run'], keep);
    report.push({ host: null, kind: agent.kind, target: target(agent), status });
    say(`  ${status.padEnd(9)} ${target(agent)}\n`);
  }
  if (!flags['dry-run']) {
    manifest.installs = manifest.installs.filter((entry) => !chosen.includes(entry));
    writeManifest(io, manifest);
  }
  if (flags.json) io.out(JSON.stringify({ changes: report }) + '\n');
  return report.some((item) => item.status === 'failed') ? 2 : 0;
}
