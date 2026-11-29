#!/usr/bin/env python3
"""Copy the companion skill to the places that ship it.

skills/ankiplusmcp/ is the copy you edit. Two more copies are generated:

- src/ankiplusmcp/companion/: the server serves it through get_guidance, so
  hosts without skill support (or students who never installed the skill) can
  still read it.
- plugins/ankiplusmcp-skill/skills/ankiplusmcp/: the skill-only Claude plugin
  for Claude Desktop and claude.ai, whose server comes from the .mcpb.

Run this after editing the skill; scripts/check_versions.py fails while the
copies differ.

Usage: python scripts/sync_companion.py
"""
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT/'skills'/'ankiplusmcp'
COPIES = (ROOT/'src'/'ankiplusmcp'/'companion', ROOT/'plugins'/'ankiplusmcp-skill'/'skills'/'ankiplusmcp')
SKIP = shutil.ignore_patterns('.DS_Store', '__pycache__')


def main():
    for copy in COPIES:
        if copy.exists():
            shutil.rmtree(copy)
        shutil.copytree(SOURCE, copy, ignore=SKIP)
        print(f'copied {SOURCE.relative_to(ROOT)} -> {copy.relative_to(ROOT)}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
