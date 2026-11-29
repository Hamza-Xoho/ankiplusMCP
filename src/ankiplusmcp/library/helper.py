"""The overnight helper: a per-user macOS LaunchAgent that runs the parse queue outside Claude.

launchd starts `<library_root>/helper/run.sh` every 30 minutes. The script checks that the Python
it points at still imports AnkiPlus (a `.mcpb` has no uninstall hook) and removes its own
LaunchAgent if not; otherwise it runs `python -m ankiplusmcp library-worker`. The worker reads
only on AC power, at night (or once, briefly, right after setup while the student is there to
click Allow on macOS privacy prompts), one chapter at a time under the same file locks as the
server. Everything that touches launchctl, pmset or caffeinate takes an injectable `run`/`platform`.
"""
from __future__ import annotations

import argparse
import os
import plistlib
import shlex
import subprocess
import sys
import time
import traceback
from datetime import datetime, timedelta
from pathlib import Path

from filelock import FileLock, Timeout

from .catalog import Catalog, is_placeholder
from .library import Library

LABEL = "com.ankiplusmcp.library"
START_INTERVAL = 1800
FIRST_PASS_MINUTES = 3
DEFAULT_MAX_MINUTES = 480
MAX_ERRORS = 3
LOG_LIMIT = 1_000_000
POWER_EVERY = 30.0


def plist_path(home) -> Path:
    return Path(home) / "Library" / "LaunchAgents" / f"{LABEL}.plist"


def script_path(library_root) -> Path:
    return Path(library_root) / "helper" / "run.sh"


def log_path(library_root) -> Path:
    return Path(library_root) / "helper" / "worker.log"


def run_now_path(library_root) -> Path:
    return Path(library_root) / "helper" / "run-now"


def _target() -> str:
    return f"gui/{os.getuid()}/{LABEL}"


def import_failures_path(library_root) -> Path:
    return Path(library_root) / "helper" / "import-failures"


def render_script(python: str, library_root: Path, plist: Path) -> str:
    """The launcher: remove the LaunchAgent once AnkiPlus is surely gone, else exec the worker.

    It removes itself at once when the Python path no longer exists, and after two runs in a row in
    which that Python cannot import AnkiPlus (counted in helper/import-failures, reset on success),
    so one bad moment (an update half-way, a slow disk) does not uninstall the helper.
    """
    py, root, pl = shlex.quote(str(python)), shlex.quote(str(library_root)), shlex.quote(str(plist))
    fails = shlex.quote(str(import_failures_path(library_root)))
    # The plist is deleted before bootout: bootout stops this very job, so anything after it may not run.
    remove = (f"  rm -f {pl} \"$FAILS\"\n"
              f"  launchctl bootout \"gui/$(id -u)/{LABEL}\" >/dev/null 2>&1\n"
              "  exit 0\n")
    return (
        "#!/bin/sh\n"
        "# AnkiPlus overnight reading. Rewritten at every AnkiPlus server start.\n"
        f"PY={py}\n"
        f"FAILS={fails}\n"
        "if [ ! -e \"$PY\" ]; then\n"
        + remove +
        "fi\n"
        "if [ ! -x \"$PY\" ] || ! \"$PY\" -c 'import ankiplusmcp' >/dev/null 2>&1; then\n"
        "  n=$(cat \"$FAILS\" 2>/dev/null)\n"
        "  case \"$n\" in ''|*[!0-9]*) n=0 ;; esac\n"
        "  n=$((n + 1))\n"
        "  if [ \"$n\" -ge 2 ]; then\n"
        + "  " + remove.replace("\n  ", "\n    ") +
        "  fi\n"
        "  echo \"$n\" > \"$FAILS\"\n"
        "  exit 0\n"
        "fi\n"
        "rm -f \"$FAILS\"\n"
        f"exec \"$PY\" -m ankiplusmcp library-worker --library-root {root}\n"
    )


def render_plist(script: Path, log: Path) -> bytes:
    return plistlib.dumps({
        "Label": LABEL,
        "ProgramArguments": ["/bin/sh", str(script)],
        "StartInterval": START_INTERVAL,
        "RunAtLoad": False,
        "ProcessType": "Background",
        "LowPriorityIO": True,
        "Nice": 10,
        "StandardOutPath": str(log),
        "StandardErrorPath": str(log),
    })


def _record(library_root, installed: bool, python: str) -> None:
    with Catalog(Path(library_root)).update() as state:
        state["helper"] = {"installed": installed, "python": python}


def _write_script(library_root, python: str, plist: Path) -> Path:
    script = script_path(library_root)
    script.parent.mkdir(parents=True, exist_ok=True)
    tmp = script.with_name(f"run.sh.{os.getpid()}.tmp")
    tmp.write_text(render_script(python, Path(library_root), plist), "utf-8")
    tmp.chmod(0o755)
    os.replace(tmp, script)
    return script


def _launchctl(run, *args) -> int:
    try:
        return run(["launchctl", *args], capture_output=True, text=True, timeout=30).returncode
    except Exception:
        return -1


def install(library_root, home, python: str = sys.executable, platform: str = sys.platform,
            run=subprocess.run) -> dict:
    """Install (or reinstall) the LaunchAgent; the outcome is recorded in library.json['helper']."""
    root = Path(library_root)
    if platform != "darwin":
        _record(root, False, python)
        return {"installed": False, "reason": "not_macos"}
    plist = plist_path(home)
    try:
        script = _write_script(root, python, plist)
        plist.parent.mkdir(parents=True, exist_ok=True)
        plist.write_bytes(render_plist(script, log_path(root)))
    except OSError:
        _record(root, False, python)
        return {"installed": False, "reason": "write"}
    _launchctl(run, "bootout", _target())  # an older copy may be loaded; failure just means it was not
    if _launchctl(run, "bootstrap", f"gui/{os.getuid()}", str(plist)) != 0:
        plist.unlink(missing_ok=True)  # never leave an agent behind that we report as not installed
        _record(root, False, python)
        return {"installed": False, "reason": "launchctl"}
    _record(root, True, python)
    return {"installed": True, "reason": None}


def refresh_script(library_root, python: str, home=None) -> None:
    """Rewrite run.sh when the helper is installed, so an updated `.mcpb` keeps working.

    When the LaunchAgent's plist is gone (the launcher removed itself, or the student removed the
    background item), record the helper as not installed so the server reads books itself. Never
    re-installs silently: the student may have removed it on purpose.
    """
    root = Path(library_root)
    helper = Catalog(root).load().get("helper") or {}
    if not helper.get("installed"):
        return
    plist = plist_path(home or Path.home())
    if not plist.exists():
        _record(root, False, helper.get("python") or python)
        return
    _write_script(root, python, plist)
    if helper.get("python") != python:
        _record(root, True, python)


def remove(home, run=subprocess.run, library_root=None) -> None:
    plist = plist_path(home)
    plist.unlink(missing_ok=True)
    _launchctl(run, "bootout", _target())
    if library_root is not None:
        state = Catalog(Path(library_root)).load().get("helper") or {}
        _record(library_root, False, state.get("python") or sys.executable)


def on_ac_power(run=subprocess.run) -> bool:
    try:
        out = run(["pmset", "-g", "ps"], capture_output=True, text=True, timeout=10)
        return "AC Power" in (out.stdout or "")
    except Exception:
        return False


def quiet_hours(now: datetime) -> bool:
    return now.hour >= 22 or now.hour < 7


def request_first_pass(library_root, run=subprocess.run) -> None:
    """Ask for a short pass now, while the student is there to answer macOS access prompts."""
    flag = run_now_path(library_root)
    flag.parent.mkdir(parents=True, exist_ok=True)
    flag.touch()
    _launchctl(run, "kickstart", _target())


# -- the worker ---------------------------------------------------------------------------------------
class _Log:
    def __init__(self, root: Path):
        self.path = log_path(root)

    def __call__(self, text: str) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            if self.path.exists() and self.path.stat().st_size > LOG_LIMIT:
                os.replace(self.path, self.path.with_suffix(".log.1"))
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(f"{datetime.now().isoformat(timespec='seconds')} {text}\n")
        except OSError:
            pass


def _chapter_state(library: Library, book_id: str, n: int) -> str:
    for rec in library.catalog.load()["books"].values():
        if rec["id"] == book_id:
            if rec["status"] != "mapped":
                return rec["status"]
            return next((c["state"] for c in rec["chapters"] if c["n"] == n), "gone")
    return "gone"


def _recheck_denied(library: Library, log) -> None:
    """Books this worker was refused earlier: if the student has since allowed access, read them again."""
    for key, rec in library.catalog.load()["books"].items():
        if rec.get("status") != "access_denied" or not rec.get("chapters"):
            continue
        try:
            if is_placeholder(os.stat(rec["path"])):  # never open a Drive placeholder
                continue
            with open(rec["path"], "rb"):
                pass
        except OSError:
            continue
        if library._set(key, rec["sha256"], status="mapped"):
            log(f"book {rec['id']}: access allowed again")


def _caffeinate(platform: str, popen):
    if platform != "darwin":
        return None
    try:  # keeps the Mac awake only while this process works; -w exits with us anyway
        return popen(["caffeinate", "-i", "-w", str(os.getpid())], stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL)
    except Exception:
        return None


def budget_minutes(now: datetime, max_minutes: float, first: bool) -> float:
    """Minutes this run may work: at night until 07:00 (and --max-minutes); a daytime first pass 3 minutes."""
    if quiet_hours(now):
        end = now.replace(hour=7, minute=0, second=0, microsecond=0)
        if now.hour >= 7:
            end += timedelta(days=1)
        return max(0.0, min(max_minutes, (end - now).total_seconds() / 60))
    return min(max_minutes, FIRST_PASS_MINUTES) if first else 0.0


class _Power:
    """AC power, asked of pmset at most once per POWER_EVERY seconds (cheap enough to check per page)."""

    def __init__(self, run, clock):
        self.run, self.clock = run, clock
        self.at, self.ok = clock(), True  # the caller has just checked

    def now(self) -> bool:
        self.at, self.ok = self.clock(), on_ac_power(self.run)
        return self.ok

    def cached(self) -> bool:
        if self.clock() - self.at >= POWER_EVERY:
            return self.now()
        return self.ok


def worker_main(argv, now=datetime.now, run=subprocess.run, platform: str = sys.platform,
                settings_path=None, ocr=None, popen=subprocess.Popen, clock=time.monotonic) -> int:
    parser = argparse.ArgumentParser(prog="ankiplusmcp library-worker",
                                     description="Read queued textbook chapters (started by the overnight helper).")
    parser.add_argument("--library-root", required=True)
    parser.add_argument("--max-minutes", type=float, default=DEFAULT_MAX_MINUTES)
    args = parser.parse_args(argv)
    root = Path(args.library_root)
    log = _Log(root)
    flag = run_now_path(root)
    first = flag.exists()
    if not on_ac_power(run):
        if first:
            log("on battery: the first pass waits for the charger")
        return 0
    if not (first or quiet_hours(now())):
        return 0
    lock = FileLock(root / ".worker.lock")
    try:
        lock.acquire(timeout=0)
    except Timeout:
        return 0  # another worker is running
    caffeinate = None
    try:
        try:
            minutes = budget_minutes(now(), args.max_minutes, first)
            if first:
                flag.unlink(missing_ok=True)
            deadline = clock() + minutes * 60
            power = _Power(run, clock)
            caffeinate = _caffeinate(platform, popen)
            if settings_path is None:
                from ..settings import library_settings_path
                settings_path = library_settings_path()
            folders = Catalog(root).load().get("folders") or []  # no rescans here: only books already mapped
            library = Library(root, folders, settings_path, ocr=ocr)
            _recheck_denied(library, log)
        except Exception:
            log("error: could not start: " + traceback.format_exc().strip().replace("\n", " | "))
            return 0
        log(f"start ({'first pass' if first else 'overnight'}, up to {minutes:g} minutes)")

        def cancel() -> bool:  # stops mid-chapter, at the next page, on time-out or unplugging
            return clock() >= deadline or not power.cached()

        errors = 0
        while True:
            if clock() >= deadline:
                log("stop: time is up")
                break
            try:
                got = library.parse_next(cancel)
            except Exception:
                errors += 1
                log("error: " + traceback.format_exc().strip().replace("\n", " | "))
                if errors >= MAX_ERRORS:
                    log("stop: too many errors")
                    break
                continue
            errors = 0
            if got is not None:
                book_id, n = got
                log(f"book {book_id} chapter {n}: {_chapter_state(library, book_id, n)}")
            if not power.ok or not power.now():
                log("stop: on battery")
                break
            if got is None:
                log("stop: time is up" if clock() >= deadline else "stop: nothing left to read")
                break
        return 0
    finally:
        if caffeinate is not None:
            try:
                caffeinate.terminate()
            except Exception:
                pass
        lock.release()
