#!/usr/bin/env python3
"""Build the student-facing release assets into dist/.

- ankiplusmcp-<version>.mcpb: the Claude Desktop extension. Double-click to
  install; Claude Desktop asks for the lecture folders and runs the server with
  its own uv, so students need no Python, Node or terminal.
- ankiplusmcp-skill.zip: the companion skill, for upload in Claude
  (Settings > Capabilities > Skills) where init cannot install it.

The bundle carries the source and a lockfile, not installed packages: uv
resolves the right wheels for each platform on first start. Previews are part
of the default install there, because a Desktop user cannot pick extras.

Usage: python scripts/build_release_assets.py [--out dist] [--skip-lock]
"""
import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SKIP = {'__pycache__', '.pytest_cache'}


def tool_list():
    """Names and first-line descriptions of the server's tools, for the manifest."""
    import asyncio
    from ankiplusmcp.server import create_server
    from ankiplusmcp.service import Service
    with tempfile.TemporaryDirectory() as tmp:
        service = Service(Path(tmp)/'w', [Path(tmp)])
        try:
            tools = asyncio.run(create_server(service).list_tools())
        finally:
            service.close()
    return [{'name': t.name, 'description': (t.description or '').strip().splitlines()[0]} for t in sorted(tools, key=lambda t: t.name)]


def copy_tree(src, dst):
    shutil.copytree(src, dst, ignore=lambda d, names: [n for n in names if n in SKIP or n.endswith(('.pyc', '.egg-info'))])


def bundle_pyproject(text):
    """Make the render extra part of the default dependencies."""
    project = tomllib.loads(text)['project']
    render = project['optional-dependencies']['render']
    deps = project['dependencies'] + [d for d in render if d not in project['dependencies']]
    new = 'dependencies = [' + ', '.join(json.dumps(d) for d in deps) + ']'
    out, count = re.subn(r'^dependencies = \[.*\]$', new, text, count=1, flags=re.M)
    if count != 1:
        raise SystemExit('could not find the dependencies line in pyproject.toml')
    return out


def build_mcpb(out, version, lock=True):
    manifest = json.loads((ROOT/'mcpb'/'manifest.json').read_text())
    if manifest['version'] != version:
        raise SystemExit(f'mcpb/manifest.json is {manifest["version"]}, pyproject.toml is {version}')
    manifest['tools'] = tool_list()
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp)/'bundle'
        stage.mkdir()
        (stage/'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
        for name in ('icon.png', 'server.py'):
            shutil.copy2(ROOT/'mcpb'/name, stage/name)
        for name in ('README.md', 'LICENSE'):
            shutil.copy2(ROOT/name, stage/name)
        (stage/'pyproject.toml').write_text(bundle_pyproject((ROOT/'pyproject.toml').read_text()))
        (stage/'src').mkdir()
        for package in ('ankiplusmcp', 'cards'):
            copy_tree(ROOT/'src'/package, stage/'src'/package)
        if lock:
            subprocess.run(['uv', 'lock', '--quiet', '--directory', str(stage)], check=True)
        target = out/f'ankiplusmcp-{version}.mcpb'
        zip_dir(stage, target)
    return target


def build_skill_zip(out):
    target = out/'ankiplusmcp-skill.zip'
    with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED) as z:
        for path in sorted((ROOT/'skills'/'ankiplusmcp').rglob('*')):
            if path.is_file():
                z.write(path, Path('ankiplusmcp')/path.relative_to(ROOT/'skills'/'ankiplusmcp'))
    return target


def zip_dir(src, target):
    with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED) as z:
        for path in sorted(src.rglob('*')):
            if path.is_file():
                z.write(path, path.relative_to(src))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--out', default=str(ROOT/'dist'))
    parser.add_argument('--skip-lock', action='store_true', help='Leave out uv.lock (for quick local checks only).')
    args = parser.parse_args(argv)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    version = tomllib.loads((ROOT/'pyproject.toml').read_text())['project']['version']
    for target in (build_mcpb(out, version, lock=not args.skip_lock), build_skill_zip(out)):
        print(f'{target}  {target.stat().st_size // 1024} KiB')
    return 0


if __name__ == '__main__':
    sys.exit(main())
