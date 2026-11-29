"""Launch-time defaults: where workspaces live, which directories may be read, and the card profile."""
from dataclasses import dataclass, replace
import json
import logging
import os
import re
from pathlib import Path
import tomllib
import platformdirs

APP = 'ankiplusmcp'
SOURCE_ROOTS_ENV = 'ANKIPLUS_SOURCE_ROOTS'
BOOKS_ENV = 'ANKIPLUS_BOOKS_FOLDERS'
LIBRARY_ROOT_ENV = 'ANKIPLUS_LIBRARY_ROOT'


# Where package managers put command-line tools such as tesseract. Desktop hosts
# (Claude Desktop) start servers with a short PATH that often leaves these out,
# so a Homebrew Tesseract would look missing.
TOOL_DIRS = {
    'darwin': ('/opt/homebrew/bin', '/usr/local/bin', '/opt/local/bin'),
    'linux': ('/usr/local/bin', '/usr/bin'),
    'win32': (r'C:\Program Files\Tesseract-OCR', r'C:\Program Files (x86)\Tesseract-OCR'),
}


def extend_tool_path(env, platform=None, exists=os.path.isdir):
    """Append the usual tool folders that exist and are missing to env['PATH']. Returns the folders added."""
    import sys
    dirs = TOOL_DIRS.get(platform or sys.platform, ())
    current = [p for p in env.get('PATH', '').split(os.pathsep) if p]
    added = [d for d in dirs if d not in current and exists(d)]
    if added:
        env['PATH'] = os.pathsep.join(current + added)
    return added


def default_workspace_root() -> Path:
    """Per-user data directory; never the working directory, which the host chooses."""
    return platformdirs.user_data_path(APP) / 'workspaces'


PLUGIN_INSTALL = 'plugin'


def env_folders(value, env):
    """Folder paths from one environment variable, separated by os.pathsep.

    The Claude plugin passes a folder list from its settings joined with commas,
    so a plugin install also splits on commas (keeping together pieces that
    name an existing folder with a comma in its name) and expands ~."""
    entries = [p for p in (value or '').split(os.pathsep) if p.strip()]
    if env.get('ANKIPLUSMCP_INSTALL') != PLUGIN_INSTALL:
        return entries
    return [os.path.expanduser(p) for entry in entries for p in _comma_split(entry)]


def _comma_split(text):
    pieces, out, i = text.split(','), [], 0
    while i < len(pieces):
        j = next((j for j in range(len(pieces), i + 1, -1)
                  if Path(os.path.expanduser(','.join(pieces[i:j]).strip())).is_dir()), i + 1)
        part = ','.join(pieces[i:j]).strip()
        if part:
            out.append(part)
        i = j
    return out


def configured_source_roots(flags, env):
    """Return (roots, origin) from --source-root flags or the environment, else None."""
    if flags:
        return [Path(p) for p in flags], 'flags'
    entries = [p for p in env_folders(env.get(SOURCE_ROOTS_ENV, ''), env) if not _HOST_PLACEHOLDER.match(p.strip())]
    if entries:
        return [Path(p) for p in entries], 'env'
    return None


def safe_cwd_root(cwd: Path, home: Path):
    """The working directory as a source root, unless it would expose the whole disk or home."""
    resolved = Path(cwd).resolve()
    if resolved == Path(resolved.anchor) or resolved == Path(home).resolve():
        return None
    return cwd


@dataclass(frozen=True)
class Profile:
    """The conventions a deployment uses when a card or target does not state its own."""
    name: str
    note_type: str
    tag_root: str


PROFILES = {
    'default': Profile('default', 'Cloze', '#AnkiPlus'),
    'coldrecall': Profile('coldrecall', 'ColdRecall Cloze', '#ColdRecall'),
}
CONFIG_ENV = 'ANKIPLUS_CONFIG'
CONFIG_KEYS = {'profile', 'note_type', 'tag_root', 'browser'}


def default_config_path() -> Path:
    return platformdirs.user_config_path(APP) / 'config.toml'


def _named(name):
    if name not in PROFILES:
        raise ValueError(f'Unknown profile {name!r}; choose one of {", ".join(sorted(PROFILES))}.')
    return PROFILES[name]


def load_profile(profile_flag, config_path, env) -> Profile:
    """A --profile flag wins outright; otherwise the config file; otherwise the default profile."""
    if profile_flag:
        return _named(profile_flag)
    explicit = config_path or (Path(env[CONFIG_ENV]) if env.get(CONFIG_ENV) else None)
    path = explicit or default_config_path()
    if not Path(path).is_file():
        if explicit:
            raise ValueError(f'Config file not found: {explicit}')
        return PROFILES['default']
    try:
        data = tomllib.loads(Path(path).read_text(encoding='utf-8'))
    except tomllib.TOMLDecodeError as exc:
        raise ValueError(f'Config file {path} is not valid TOML: {exc}') from exc
    unknown = sorted(set(data) - CONFIG_KEYS)
    if unknown:
        raise ValueError(f'Unknown config key {unknown[0]!r} in {path}; allowed: {", ".join(sorted(CONFIG_KEYS))}.')
    overrides = {key: data[key] for key in ('note_type', 'tag_root') if key in data}
    if any(not isinstance(value, str) or not value.strip() for value in overrides.values()):
        raise ValueError(f'note_type and tag_root in {path} must be non-empty text.')
    return replace(_named(data.get('profile', 'default')), **overrides)


BROWSER_CHOICES = ('auto', 'chromium', 'chrome')


def _valid_browser(value, origin):
    if isinstance(value, str) and (value in BROWSER_CHOICES or (Path(value).is_absolute() and Path(value).is_file())):
        return value
    raise ValueError(f'Invalid browser {value!r} from {origin}; use auto, chromium, chrome, or the absolute path of an existing browser program.')


def load_browser(browser_flag, config_path, env) -> str:
    """A --browser flag wins outright; otherwise the config file; otherwise `auto`."""
    if browser_flag:
        return _valid_browser(browser_flag, '--browser')
    explicit = config_path or (Path(env[CONFIG_ENV]) if env.get(CONFIG_ENV) else None)
    path = explicit or default_config_path()
    if not Path(path).is_file():
        if explicit:
            raise ValueError(f'Config file not found: {explicit}')
        return 'auto'
    try:
        data = tomllib.loads(Path(path).read_text(encoding='utf-8'))
    except tomllib.TOMLDecodeError as exc:
        raise ValueError(f'Config file {path} is not valid TOML: {exc}') from exc
    return _valid_browser(data['browser'], str(path)) if 'browser' in data else 'auto'


_HOST_PLACEHOLDER = re.compile(r'^\$\{.*\}$')


def configured_books_folders(flags, env):
    """Books folders from --books flags (which win) or the environment; empty entries are dropped, and so
    are unexpanded host placeholders such as `${user_config.books_folders}` (Claude Desktop passes one
    when the optional Books folder field is left empty)."""
    def keep(p):
        return bool(p) and not _HOST_PLACEHOLDER.match(p.strip())
    entries = [p for p in (flags or []) if keep(p)] or [p for p in env_folders(env.get(BOOKS_ENV, ''), env) if keep(p)]
    return [Path(p) for p in entries]


def default_library_root() -> Path:
    return platformdirs.user_data_path(APP) / 'library'


def library_settings_path() -> Path:
    return platformdirs.user_config_path(APP) / 'library-settings.json'


STUDY_MODES = ('slides', 'books', 'both')
CONFLICT_RULES = ('slides', 'book', 'ask')
PARSERS = ('local', 'llamaparse')


@dataclass(frozen=True)
class LibrarySettings:
    study_mode: str | None = None
    conflict_rule: str | None = None
    current_subjects: tuple[str, ...] = ()
    parser: str = 'local'


def _validated(settings: LibrarySettings) -> LibrarySettings:
    if settings.study_mode is not None and settings.study_mode not in STUDY_MODES:
        raise ValueError(f'study_mode must be one of {", ".join(STUDY_MODES)}.')
    if settings.conflict_rule is not None and settings.conflict_rule not in CONFLICT_RULES:
        raise ValueError(f'conflict_rule must be one of {", ".join(CONFLICT_RULES)}.')
    if settings.parser not in PARSERS:
        raise ValueError(f'parser must be one of {", ".join(PARSERS)}.')
    subjects = settings.current_subjects
    if (not isinstance(subjects, (list, tuple)) or len(subjects) > 20
            or any(not isinstance(x, str) or not x.strip() or len(x) > 60 for x in subjects)):
        raise ValueError('current_subjects must be at most 20 non-empty names of at most 60 characters.')
    return replace(settings, current_subjects=tuple(subjects))


def load_library_settings(path: Path):
    """Stored library settings, or None when the file does not exist (setup needed)."""
    path = Path(path)
    if not path.is_file(): return None
    try: data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise ValueError(f'The library settings file is not readable: {exc}') from exc
    if not isinstance(data, dict):
        raise ValueError('The library settings file does not hold settings.')
    known = {k: data[k] for k in LibrarySettings.__dataclass_fields__ if k in data}
    return _validated(LibrarySettings(**known))


def save_library_settings(path: Path, **changes) -> LibrarySettings:
    """Merge changes into the stored settings, validate, and write atomically; a refused change writes nothing."""
    from cards.common.files import atomic_write
    unknown = sorted(set(changes) - set(LibrarySettings.__dataclass_fields__))
    if unknown: raise ValueError(f'Unknown library setting {unknown[0]!r}.')
    try:
        stored = load_library_settings(path)
    except (ValueError, TypeError) as exc:  # corrupt or hand-edited: start again rather than block setup
        logging.getLogger(__name__).warning('library settings file unreadable, replacing it: %s', exc)
        stored = None
    updated = _validated(replace(stored or LibrarySettings(), **changes))
    data = {k: list(v) if isinstance(v, tuple) else v for k, v in vars(updated).items()}
    atomic_write(path, json.dumps(data, indent=2, sort_keys=True) + '\n')
    return updated
