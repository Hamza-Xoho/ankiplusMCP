#!/usr/bin/env python3
"""Copy the companion skill into the Python package so the server can serve it.

skills/ankiplusmcp/ is the copy you edit. The server ships a second copy in
src/ankiplusmcp/companion/ so hosts without skill support (or students who never
installed the skill) can still read it through get_guidance. Run this after
editing the skill; scripts/check_versions.py fails while the copies differ.

Usage: python scripts/sync_companion.py
"""
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT/'skills'/'ankiplusmcp'
COPY = ROOT/'src'/'ankiplusmcp'/'companion'


def main():
    if COPY.exists():
        shutil.rmtree(COPY)
    shutil.copytree(SOURCE, COPY)
    print(f'copied {SOURCE.relative_to(ROOT)} -> {COPY.relative_to(ROOT)}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
