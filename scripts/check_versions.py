#!/usr/bin/env python3
"""Fail when release metadata or the packaged companion skill have drifted.

The launcher installs the Python package tagged with its own version, and the
Claude Desktop extension manifest carries the same number, so all three must
move together. The server also ships a copy of the companion skill, which must
match skills/ankiplusmcp/ (refresh it with scripts/sync_companion.py).

Usage: python scripts/check_versions.py
"""
import filecmp
import json
from pathlib import Path
import sys
import tomllib


def versions(root):
    root = Path(root)
    found = {
        'package.json': json.loads((root/'package.json').read_text())['version'],
        'pyproject.toml': tomllib.loads((root/'pyproject.toml').read_text())['project']['version'],
    }
    manifest = root/'mcpb'/'manifest.json'
    if manifest.exists():
        found['mcpb/manifest.json'] = json.loads(manifest.read_text())['version']
    return found


def companion_drift(root):
    """Relative paths that differ between the skill and the packaged copy."""
    root = Path(root)
    source, copy = root/'skills'/'ankiplusmcp', root/'src'/'ankiplusmcp'/'companion'
    if not source.is_dir():
        return []
    if not copy.is_dir():
        return ['(packaged copy missing)']
    names = lambda base: {p.relative_to(base) for p in base.rglob('*') if p.is_file()}
    left, right = names(source), names(copy)
    drift = sorted(str(p) for p in left ^ right)
    drift += sorted(str(p) for p in left & right if not filecmp.cmp(source/p, copy/p, shallow=False))
    return drift


def main(root=None):
    root = root or Path(__file__).resolve().parents[1]
    found = versions(root)
    status = 0
    if len(set(found.values())) != 1:
        for name, version in found.items():
            print(f'{name}: {version}')
        status = 1
    drift = companion_drift(root)
    if drift:
        print('companion skill copy differs from skills/ankiplusmcp (run scripts/sync_companion.py):')
        for name in drift:
            print(f'  {name}')
        status = 1
    return status


if __name__ == '__main__':
    sys.exit(main())
