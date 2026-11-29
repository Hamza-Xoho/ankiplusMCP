// A private, already-installed copy of the Python server that host configs
// point at directly. Starting it needs no network, no Node and no PATH lookup,
// which is what GUI hosts such as Claude Desktop need: they start servers with
// a short PATH, and a lecture-hall network can be down when the host starts.
import { createHash } from 'node:crypto';
import { existsSync, readdirSync, rmSync } from 'node:fs';
import { join } from 'node:path';
import { run } from './serve.mjs';
import { pySpec, VERSION } from './spec.mjs';

export const PYTHON_REQUEST = '>=3.12';

/** Per-user data folder for the launcher: install records and runtimes. */
export function dataDir({ env, homedir, platform }) {
  if (platform === 'darwin') return join(homedir, 'Library', 'Application Support', 'ankiplusmcp');
  if (platform === 'win32') return join(env.LOCALAPPDATA || join(homedir, 'AppData', 'Local'), 'ankiplusmcp');
  return join(env.XDG_DATA_HOME || join(homedir, '.local', 'share'), 'ankiplusmcp');
}

/** One folder per release; a development spec gets its own folder so it never masquerades as a release. */
export function runtimeDir(io) {
  const spec = pySpec(io.env);
  const name = io.env.ANKIPLUSMCP_PY_SPEC ? `dev-${createHash('sha256').update(spec).digest('hex').slice(0, 10)}` : VERSION;
  return join(dataDir(io), 'runtime', name);
}

export function runtimeBin(dir, platform) {
  return platform === 'win32' ? join(dir, 'Scripts', 'ankiplusmcp.exe') : join(dir, 'bin', 'ankiplusmcp');
}

/** The runtime for this launcher version, if it is installed and starts. */
export function installedRuntime(io) {
  const bin = runtimeBin(runtimeDir(io), io.platform);
  if (!existsSync(bin)) return null;
  return io.exec([bin, '--version']).status === 0 ? bin : null;
}

/**
 * Create the virtual environment and install the server into it. uv fetches a
 * suitable Python itself when the system has none. stdout is never used: the
 * launcher may be talking MCP on it.
 */
export async function installRuntime(uv, io, { quiet = false } = {}) {
  const dir = runtimeDir(io);
  rmSync(dir, { recursive: true, force: true });
  const flags = quiet ? ['--quiet'] : [];
  const venv = await run(uv, ['venv', ...flags, '--python', PYTHON_REQUEST, dir], { stdoutToStderr: true });
  if (venv.code !== 0) throw new Error(`uv venv exited with ${venv.code}.`);
  const pip = await run(uv, ['pip', 'install', ...flags, '--python', dir, pySpec(io.env)], { stdoutToStderr: true });
  if (pip.code !== 0) {
    rmSync(dir, { recursive: true, force: true });
    throw new Error(`uv pip install exited with ${pip.code}.`);
  }
  const bin = runtimeBin(dir, io.platform);
  if (!existsSync(bin)) throw new Error(`the install finished but ${bin} is missing.`);
  return { dir, bin };
}

/** Release numbers as comparable arrays, newest first. */
const byVersionDesc = (a, b) => {
  const [x, y] = [a, b].map((name) => name.split('.').map(Number));
  for (let i = 0; i < 3; i += 1) if (x[i] !== y[i]) return y[i] - x[i];
  return 0;
};

/**
 * Remove release runtimes nothing uses any more. The newest two releases stay
 * even when unused, because a host that has not restarted yet may still be
 * running the previous one; development runtimes are never touched.
 */
export function pruneRuntimes(io, inUse) {
  const root = join(dataDir(io), 'runtime');
  let names;
  try { names = readdirSync(root); } catch { return []; }
  const releases = names.filter((name) => /^\d+\.\d+\.\d+$/.test(name)).sort(byVersionDesc);
  const keep = new Set([...inUse, ...releases.slice(0, 2).map((name) => join(root, name))]);
  const removed = releases.map((name) => join(root, name)).filter((dir) => !keep.has(dir));
  for (const dir of removed) rmSync(dir, { recursive: true, force: true });
  return removed;
}
