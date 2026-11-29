#!/usr/bin/env python3
"""Decide and prepare the next release from what was merged since the last tag.

  python scripts/release.py plan [--bump auto|patch|minor|major]
      Prints the next version, or nothing when no merged change reaches
      students (only docs, tests or CI changed).
  python scripts/release.py bump VERSION [--date YYYY-MM-DD]
      Writes VERSION into package.json, pyproject.toml, mcpb/manifest.json and
      both Claude plugin manifests (.claude-plugin/, plugins/ankiplusmcp-skill/)
      and turns CHANGELOG.md's "Unreleased" section (plus the merged PR titles)
      into the VERSION section, and records the skill's hash in
      launcher/lib/released-skills.json so later installs recognise this
      release's copy of the skill as their own. Run `uv lock` afterwards.

Bump rules: a breaking change (`type!:` or "BREAKING CHANGE" in the message)
is a minor bump before 1.0 and a major one after; `feat:` is a minor bump from
1.0 on; everything else is a patch.
"""
import argparse
import datetime
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
# Paths whose changes reach an installed copy: the server, launcher, skill and their metadata.
SHIPPED = ('src/', 'launcher/cli.mjs', 'launcher/lib/', 'skills/', 'mcpb/', '.claude-plugin/', 'plugins/', 'pyproject.toml', 'package.json', 'uv.lock')
RELEASE_SUBJECT = re.compile(r'^release: v?\d+\.\d+\.\d+')


def git(*args, root=ROOT):
    return subprocess.run(['git', *args], cwd=root, check=True, capture_output=True, text=True).stdout


def last_tag(root=ROOT):
    tags = [t for t in git('tag', '--list', 'v*', '--merged', 'HEAD', root=root).split() if parse(t)]
    return max(tags, key=parse) if tags else None


def parse(version):
    m = re.fullmatch(r'v?(\d+)\.(\d+)\.(\d+)', version.strip())
    return tuple(int(x) for x in m.groups()) if m else None


def commits_since(tag, root=ROOT):
    """[(subject, body, files)] for each commit after tag, oldest first, release commits left out."""
    span = f'{tag}..HEAD' if tag else 'HEAD'
    out = git('log', '--reverse', '--format=%x1e%s%x1f%b%x1f', '--name-only', span, root=root)
    found = []
    for chunk in out.split('\x1e')[1:]:
        subject, body, names = (chunk.split('\x1f') + ['', ''])[:3]
        if RELEASE_SUBJECT.match(subject):
            continue
        found.append((subject.strip(), body.strip(), [n for n in names.split('\n') if n.strip()]))
    return found


def shipped(files):
    return any(f.startswith(SHIPPED) for f in files)


def bump_kind(commits):
    kind = 'patch'
    for subject, body, _ in commits:
        if re.match(r'^\w+(\([^)]*\))?!:', subject) or 'BREAKING CHANGE' in body:
            return 'breaking'
        if re.match(r'^feat(\([^)]*\))?:', subject):
            kind = 'feat'
    return kind


def next_version(current, kind):
    major, minor, patch = current
    if kind == 'major' or (kind == 'breaking' and major >= 1):
        return f'{major + 1}.0.0'
    if kind == 'minor' or kind == 'breaking' or (kind == 'feat' and major >= 1):
        return f'{major}.{minor + 1}.0'
    return f'{major}.{minor}.{patch + 1}'


def plan(root=ROOT, bump='auto'):
    tag = last_tag(root)
    commits = commits_since(tag, root)
    if bump == 'auto' and not any(shipped(files) for _, _, files in commits):
        return None
    if bump != 'auto' and not commits:
        return None
    current = parse(tag) if tag else parse(json.loads((root/'package.json').read_text())['version'])
    return next_version(current, bump_kind(commits) if bump == 'auto' else bump)


def set_versions(root, version):
    for name in ('package.json', 'mcpb/manifest.json', '.claude-plugin/plugin.json', 'plugins/ankiplusmcp-skill/.claude-plugin/plugin.json'):
        path = root/name
        if not path.exists() and name != 'package.json':
            continue
        text = path.read_text()
        new, count = re.subn(r'("version":\s*")[^"]+(")', rf'\g<1>{version}\g<2>', text, count=1)
        assert count == 1, f'no version in {name}'
        path.write_text(new)
    path = root/'pyproject.toml'
    new, count = re.subn(r'(?m)^(version\s*=\s*")[^"]+(")', rf'\g<1>{version}\g<2>', path.read_text(), count=1)
    assert count == 1, 'no version in pyproject.toml'
    path.write_text(new)


def changelog(root, version, date, merged):
    """Rename "## Unreleased" to the release (or add a section) and list the merged PR titles under it."""
    path = root/'CHANGELOG.md'
    text = path.read_text()
    heading = f'## {version} ({date})'
    listing = ''.join(f'- {subject}\n' for subject in merged)
    unreleased = re.search(r'(?m)^## Unreleased[ \t]*\n', text)
    if unreleased:
        rest = text[unreleased.end():]
        nxt = re.search(r'(?m)^## ', rest)
        notes = (rest[:nxt.start()] if nxt else rest).strip()
        after = rest[nxt.start():] if nxt else ''
        body = (notes + '\n\n' if notes else '') + ('Merged:\n\n' + listing if listing else '')
        text = text[:unreleased.start()] + f'{heading}\n\n{body.rstrip()}\n\n' + after
    else:
        first = re.search(r'(?m)^## ', text)
        section = f'{heading}\n\n' + (('Merged:\n\n' + listing) if listing else '- Maintenance release.\n') + '\n'
        text = text[:first.start()] + section + text[first.start():] if first else text.rstrip() + '\n\n' + section
    path.write_text(text)


JUNK = {'.DS_Store', 'Thumbs.db', 'desktop.ini'}  # file-manager droppings the launcher ignores too


def skill_hash(skill):
    """The launcher's dirHash (launcher/lib/init.mjs): every file's relative path and bytes, in sorted order."""
    digest = hashlib.sha256()

    def walk(folder, prefix=''):
        for name in sorted(p.name for p in folder.iterdir()):
            path, rel = folder/name, f'{prefix}/{name}' if prefix else name
            if path.is_dir():
                walk(path, rel)
            elif name not in JUNK:
                digest.update(rel.encode() + b'\0' + path.read_bytes() + b'\0')
    walk(skill)
    return digest.hexdigest()


def record_skill(root, version):
    skill, path = root/'skills'/'ankiplusmcp', root/'launcher'/'lib'/'released-skills.json'
    if not skill.is_dir():
        return
    known = json.loads(path.read_text()) if path.exists() else {}
    known[version] = skill_hash(skill)
    path.write_text(json.dumps(known, indent=2) + '\n')


def bump(root, version, date):
    if not parse(version):
        raise SystemExit(f'not a version: {version}')
    merged = [s for s, _, files in commits_since(last_tag(root), root) if shipped(files)]
    set_versions(root, version)
    changelog(root, version, date, merged)
    record_skill(root, version)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser('plan')
    p.add_argument('--bump', choices=('auto', 'patch', 'minor', 'major'), default='auto')
    b = sub.add_parser('bump')
    b.add_argument('version')
    b.add_argument('--date', default=datetime.date.today().isoformat())
    args = parser.parse_args(argv)
    if args.command == 'plan':
        version = plan(ROOT, args.bump)
        if version:
            print(version)
        return 0
    bump(ROOT, args.version, args.date)
    return 0


if __name__ == '__main__':
    sys.exit(main())
