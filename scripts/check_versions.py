#!/usr/bin/env python3
"""Fail when release metadata or the packaged companion skill have drifted.

The launcher installs the Python package tagged with its own version, and the
Claude Desktop extension manifest and the two Claude plugin manifests carry the
same number, so they must all move together (a plugin host updates only when the
plugin's version changes). The server and the skill-only plugin also ship copies
of the companion skill, which must match skills/ankiplusmcp/ (refresh them with
scripts/sync_companion.py).

Usage: python scripts/check_versions.py
"""
import filecmp
import json
from pathlib import Path
import sys
import tomllib


MANIFESTS = ('mcpb/manifest.json', '.claude-plugin/plugin.json', 'plugins/ankiplusmcp-skill/.claude-plugin/plugin.json')
COPIES = ('src/ankiplusmcp/companion', 'plugins/ankiplusmcp-skill/skills/ankiplusmcp')
JUNK = {'.DS_Store'}


def versions(root):
    root = Path(root)
    found = {
        'package.json': json.loads((root/'package.json').read_text())['version'],
        'pyproject.toml': tomllib.loads((root/'pyproject.toml').read_text())['project']['version'],
    }
    for name in MANIFESTS:
        if (root/name).exists():
            found[name] = json.loads((root/name).read_text())['version']
    return found


def companion_drift(root):
    """Relative paths that differ between the skill and each shipped copy."""
    root = Path(root)
    source = root/'skills'/'ankiplusmcp'
    if not source.is_dir():
        return []
    names = lambda base: {p.relative_to(base) for p in base.rglob('*') if p.is_file() and p.name not in JUNK}
    drift = []
    for rel in COPIES:
        copy = root/rel
        if not copy.is_dir():
            if rel == COPIES[0] or (root/'plugins').is_dir():
                drift.append(f'{rel}: (copy missing)')
            continue
        left, right = names(source), names(copy)
        differ = sorted(left ^ right) + sorted(p for p in left & right if not filecmp.cmp(source/p, copy/p, shallow=False))
        drift += [f'{rel}: {p}' for p in differ]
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
        print('a companion skill copy differs from skills/ankiplusmcp (run scripts/sync_companion.py):')
        for name in drift:
            print(f'  {name}')
        status = 1
    return status


if __name__ == '__main__':
    sys.exit(main())
