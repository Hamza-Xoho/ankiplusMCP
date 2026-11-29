"""The overnight helper (macOS LaunchAgent), the worker and the in-server fallback.

Never calls the real launchctl, pmset or caffeinate: every test injects `run` and `platform`.
"""
from __future__ import annotations

import os
import plistlib
import stat
import subprocess
import time
from datetime import datetime
from pathlib import Path

import pytest
from filelock import FileLock

from ankiplusmcp.library import Library, helper, messages

NIGHT = datetime(2026, 11, 29, 23, 30)
NOON = datetime(2026, 11, 29, 12, 0)
AC = "Now drawing from 'AC Power'\n -InternalBattery-0 (id=1)\t100%; charged; 0:00 remaining present: true\n"
BATTERY = "Now drawing from 'Battery Power'\n -InternalBattery-0 (id=1)\t80%; discharging\n"


class FakeRun:
    """Records commands; `pmset` answers from `power` (one entry per call, the last one repeats)."""

    def __init__(self, power=(AC,), bootstrap_rc=0):
        self.calls: list[list[str]] = []
        self.power = list(power)
        self.bootstrap_rc = bootstrap_rc

    def __call__(self, cmd, **kwargs):
        cmd = [str(c) for c in cmd]
        self.calls.append(cmd)
        if cmd[0] == "pmset":
            out = self.power.pop(0) if len(self.power) > 1 else self.power[0]
            return subprocess.CompletedProcess(cmd, 0, stdout=out, stderr="")
        rc = self.bootstrap_rc if cmd[:2] == ["launchctl", "bootstrap"] else 0
        return subprocess.CompletedProcess(cmd, rc, stdout="", stderr="")

    def launchctl(self):
        return [c for c in self.calls if c[0] == "launchctl"]

    def pmset_calls(self):
        return sum(1 for c in self.calls if c[0] == "pmset")


@pytest.fixture
def text_lib(tmp_path, make_book):
    """A mapped library: one book with three chapters, every page with a good text layer (no OCR)."""
    books = tmp_path / "Books"
    (books / "Anatomy").mkdir(parents=True)
    make_book(pages=9, toc=[[1, "Pharynx", 1], [1, "Larynx", 4], [1, "Thorax", 7]],
              path=books / "Anatomy" / "Notes.pdf")
    settings = tmp_path / "config" / "library-settings.json"
    library = Library(tmp_path / "library", [books], settings)
    library.refresh(force=True, wait=None)
    return library, settings


def _states(library):
    (rec,) = library.catalog.load()["books"].values()
    return [c["state"] for c in rec["chapters"]]


def _work(library, settings, run, now=NIGHT, extra=()):
    return helper.worker_main(["--library-root", str(library.root), *extra], now=lambda: now, run=run,
                              platform="linux", settings_path=settings, ocr=lambda page: "")


# -- install / remove -----------------------------------------------------------------------------
def test_install_is_noop_off_macos(tmp_path):
    run = FakeRun()
    out = helper.install(tmp_path / "library", tmp_path, python="/usr/bin/python3", platform="linux", run=run)
    assert out == {"installed": False, "reason": "not_macos"}
    assert run.calls == []
    assert not helper.plist_path(tmp_path).exists()


def test_install_writes_plist_and_bootstraps(tmp_path):
    run = FakeRun()
    root = tmp_path / "library"
    out = helper.install(root, tmp_path, python="/opt/py/bin/python3", platform="darwin", run=run)
    assert out == {"installed": True, "reason": None}
    plist = helper.plist_path(tmp_path)
    assert plist == tmp_path / "Library" / "LaunchAgents" / "com.ankiplusmcp.library.plist"
    data = plistlib.loads(plist.read_bytes())
    script = root / "helper" / "run.sh"
    assert data["ProcessType"] == "Standard"  # "Background" throttles OCR ~100x on Apple Silicon
    assert data["Label"] == helper.LABEL == "com.ankiplusmcp.library"
    assert data["ProgramArguments"] == ["/bin/sh", str(script)]
    assert data["StartInterval"] == 1800 and data["RunAtLoad"] is False
    assert "LowPriorityIO" not in data and data["Nice"] == 5
    assert data["StandardOutPath"] == data["StandardErrorPath"] == str(root / "helper" / "worker.log")
    text = script.read_text()
    assert "/opt/py/bin/python3" in text and "library-worker --library-root" in text and str(root) in text
    uid = os.getuid()
    calls = run.launchctl()
    assert calls[0][:2] == ["launchctl", "bootout"]
    assert calls[-1] == ["launchctl", "bootstrap", f"gui/{uid}", str(plist)]
    state = Library(root, [], tmp_path / "s.json").catalog.load()
    assert state["helper"] == {"installed": True, "python": "/opt/py/bin/python3"}


def test_install_reports_launchctl_failure(tmp_path):
    run = FakeRun(bootstrap_rc=5)
    root = tmp_path / "library"
    out = helper.install(root, tmp_path, python="/opt/py/bin/python3", platform="darwin", run=run)
    assert out == {"installed": False, "reason": "launchctl"}
    assert not helper.plist_path(tmp_path).exists()
    assert Library(root, [], tmp_path / "s.json").catalog.load()["helper"]["installed"] is False


def test_remove_boots_out_and_deletes_plist(tmp_path):
    run = FakeRun()
    helper.install(tmp_path / "library", tmp_path, python="/p", platform="darwin", run=run)
    run.calls.clear()
    helper.remove(tmp_path, run=run, library_root=tmp_path / "library")
    assert run.launchctl()[0][:2] == ["launchctl", "bootout"]
    assert not helper.plist_path(tmp_path).exists()
    assert Library(tmp_path / "library", [], tmp_path / "s.json").catalog.load()["helper"]["installed"] is False


def test_refresh_script_rewrites_only_when_installed(tmp_path):
    root = tmp_path / "library"
    helper.refresh_script(root, "/new/python", home=tmp_path)
    assert not (root / "helper" / "run.sh").exists()
    helper.install(root, tmp_path, python="/old/python", platform="darwin", run=FakeRun())
    helper.refresh_script(root, "/new/python", home=tmp_path)
    text = (root / "helper" / "run.sh").read_text()
    assert "/new/python" in text and "/old/python" not in text
    assert Library(root, [], tmp_path / "s.json").catalog.load()["helper"]["python"] == "/new/python"


def test_script_self_removes_when_python_is_gone(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    calls = tmp_path / "launchctl.log"
    fake = bin_dir / "launchctl"
    fake.write_text(f'#!/bin/sh\necho "$@" >> "{calls}"\n')
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    plist = helper.plist_path(tmp_path)
    plist.parent.mkdir(parents=True)
    plist.write_bytes(b"<plist/>")
    script = tmp_path / "run.sh"
    script.write_text(helper.render_script("/nonexistent", tmp_path / "library", plist))
    env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}"}
    done = subprocess.run(["/bin/sh", str(script)], env=env, capture_output=True, text=True, timeout=30)
    assert done.returncode == 0
    assert not plist.exists()
    logged = calls.read_text()
    assert "bootout" in logged and f"gui/{os.getuid()}/com.ankiplusmcp.library" in logged


def test_script_runs_worker_when_python_works(tmp_path):
    """A python that imports ankiplusmcp gets exec'd with the worker command (a stub python records argv)."""
    stub = tmp_path / "python"
    argv_log = tmp_path / "argv.log"
    stub.write_text(f'#!/bin/sh\nif [ "$1" = "-c" ]; then exit 0; fi\necho "$@" > "{argv_log}"\n')
    stub.chmod(stub.stat().st_mode | stat.S_IEXEC)
    plist = helper.plist_path(tmp_path)
    script = tmp_path / "run.sh"
    script.write_text(helper.render_script(str(stub), tmp_path / "my library", plist))
    subprocess.run(["/bin/sh", str(script)], check=True, timeout=30)
    assert argv_log.read_text().strip() == f"-m ankiplusmcp library-worker --library-root {tmp_path / 'my library'}"


# -- power, quiet hours, first pass ---------------------------------------------------------------
def test_on_ac_power_reads_pmset_and_fails_closed():
    assert helper.on_ac_power(FakeRun(power=(AC,))) is True
    assert helper.on_ac_power(FakeRun(power=(BATTERY,))) is False

    def boom(cmd, **kw):
        raise FileNotFoundError("pmset")
    assert helper.on_ac_power(boom) is False


def test_quiet_hours():
    assert helper.quiet_hours(datetime(2026, 1, 1, 22, 0))
    assert helper.quiet_hours(datetime(2026, 1, 1, 3, 15))
    assert not helper.quiet_hours(datetime(2026, 1, 1, 7, 0))
    assert not helper.quiet_hours(datetime(2026, 1, 1, 21, 59))


def test_request_first_pass_touches_flag_and_kickstarts(tmp_path):
    run = FakeRun()
    helper.request_first_pass(tmp_path / "library", run=run)
    assert (tmp_path / "library" / "helper" / "run-now").exists()
    assert run.launchctl() == [["launchctl", "kickstart", f"gui/{os.getuid()}/com.ankiplusmcp.library"]]


# -- the worker -----------------------------------------------------------------------------------
def test_worker_skips_on_battery(text_lib):
    library, settings = text_lib
    assert _work(library, settings, FakeRun(power=(BATTERY,))) == 0
    assert _states(library) == ["mapped"] * 3


def test_worker_parses_everything_at_night_on_power(text_lib):
    library, settings = text_lib
    assert _work(library, settings, FakeRun()) == 0
    assert _states(library) == ["parsed"] * 3
    log = (library.root / "helper" / "worker.log").read_text()
    assert sum("chapter" in line for line in log.splitlines()) == 3


def test_worker_runs_first_pass_outside_quiet_hours_and_clears_flag(text_lib):
    library, settings = text_lib
    assert _work(library, settings, FakeRun(), now=NOON) == 0
    assert _states(library) == ["mapped"] * 3  # daytime without a request: nothing
    flag = library.root / "helper" / "run-now"
    flag.parent.mkdir(parents=True, exist_ok=True)
    flag.touch()
    assert _work(library, settings, FakeRun(), now=NOON) == 0
    assert not flag.exists()
    assert _states(library) == ["parsed"] * 3


def test_worker_single_instance(text_lib):
    library, settings = text_lib
    held = FileLock(library.root / ".worker.lock")
    held.acquire(timeout=0)
    try:
        assert _work(library, settings, FakeRun()) == 0
    finally:
        held.release()
    assert _states(library) == ["mapped"] * 3


def test_worker_stops_when_power_is_unplugged_between_chapters(text_lib):
    library, settings = text_lib
    run = FakeRun(power=(AC, BATTERY))
    assert _work(library, settings, run) == 0
    assert _states(library) == ["parsed", "mapped", "mapped"]
    assert run.pmset_calls() == 2


def test_worker_time_cap(text_lib):
    library, settings = text_lib
    assert _work(library, settings, FakeRun(), extra=("--max-minutes", "0")) == 0
    assert _states(library) == ["mapped"] * 3


def test_worker_survives_a_corrupt_library_json(text_lib):
    library, settings = text_lib
    log = library.root / "helper" / "worker.log"
    library.catalog.path.write_text("{not json", "utf-8")
    assert _work(library, settings, FakeRun()) == 0  # unreadable JSON reads as an empty library
    library.catalog.path.write_text('{"books": []}', "utf-8")  # valid JSON, wrong shape: setup fails
    assert _work(library, settings, FakeRun()) == 0
    lines = log.read_text().splitlines()
    assert sum("could not start" in line for line in lines) == 1
    library.catalog.path.write_text('{"books": {"x": {"status": "mapped"}}}', "utf-8")  # parse_next raises
    assert _work(library, settings, FakeRun()) == 0
    assert "stop: too many errors" in log.read_text()


def test_permission_error_marks_book_access_denied(tmp_path, make_book):
    books = tmp_path / "Books"
    books.mkdir()
    make_book(pages=4, toc=[[1, "One", 1], [1, "Two", 3]], body={2: ""}, path=books / "Scan.pdf")
    library = Library(tmp_path / "library", [books], tmp_path / "s.json")
    library.refresh(force=True, wait=None)

    def denied(path):
        raise PermissionError(1, "Operation not permitted", path)
    library._open = denied
    library.ocr = lambda page: "text"
    while library.parse_next() is not None:
        pass
    (rec,) = library.catalog.load()["books"].values()
    assert rec["status"] == "access_denied"
    assert messages.access_denied(rec["title"]) in library.status()["needs_you"]


def test_main_dispatches_library_worker(monkeypatch):
    from ankiplusmcp import __main__ as entry
    seen = []
    monkeypatch.setattr(helper, "worker_main", lambda argv: seen.append(argv) or 0)
    assert "library-worker" in entry.COMMANDS
    assert entry.main(["library-worker", "--library-root", "/x"]) == 0
    assert seen == [["--library-root", "/x"]]


# -- in-server fallback and the tool --------------------------------------------------------------
def test_background_fallback_parses_and_stops(text_lib):
    library, _ = text_lib
    thread = library.start_background(pause=0)
    deadline = time.monotonic() + 30
    while _states(library) != ["parsed"] * 3 and time.monotonic() < deadline:
        time.sleep(0.05)
    assert _states(library) == ["parsed"] * 3
    assert library.start_background(pause=0) is thread  # one fallback thread at a time
    library.stop_background()
    thread.join(5)
    assert not thread.is_alive()


def test_start_overnight_reading_off_macos_falls_back(text_lib, tmp_path):
    library, _ = text_lib
    out = library.start_overnight_reading(home=tmp_path, platform="linux", run=FakeRun())
    assert out == {"installed": False, "message": messages.overnight_fallback()}
    assert out["message"] == ("I couldn't set up overnight reading on this Mac, so I'll read your books "
                              "while Claude is open instead.")
    assert library._background is not None and library._background.is_alive()
    library.stop_background()


def test_start_overnight_reading_on_mac_requests_first_pass(text_lib, tmp_path):
    library, _ = text_lib
    run = FakeRun()
    out = library.start_overnight_reading(home=tmp_path, platform="darwin", run=run, python="/p")
    assert out == {"installed": True, "message": messages.overnight_ready()}
    assert out["message"] == ("I've set up overnight reading. If your Mac asks whether AnkiPlus can access files "
                              "in Google Drive or a folder, click Allow. You may also see a notice that a "
                              "background item was added; that's this.")
    assert (library.root / "helper" / "run-now").exists()
    assert run.launchctl()[-1][:2] == ["launchctl", "kickstart"]
    assert library._background is None


def test_server_exposes_start_overnight_reading(tmp_path, books_dir):
    from ankiplusmcp.server import API, create_server
    from ankiplusmcp.service import Service
    import asyncio
    s = Service(tmp_path / "work", [tmp_path], books_folders=[books_dir], library_root=tmp_path / "library",
                library_settings=tmp_path / "config" / "library-settings.json")
    try:
        assert s.library._background is None  # constructing the service starts no fallback
        tools = {t.name: t for t in asyncio.run(create_server(s).list_tools())}
        assert tools["start_overnight_reading"].annotations.readOnlyHint is False
        if os.uname().sysname != "Darwin":
            out = API(s).start_overnight_reading()
            assert out["installed"] is False and out["message"] == messages.overnight_fallback()
    finally:
        s.library.stop_background()
        s.close()


def test_server_start_runs_fallback_only_without_helper(tmp_path, books_dir):
    from ankiplusmcp import __main__ as entry
    from ankiplusmcp.service import Service
    s = Service(tmp_path / "work", [tmp_path], books_folders=[books_dir], library_root=tmp_path / "library",
                library_settings=tmp_path / "config" / "library-settings.json")
    home = tmp_path / "home"
    plist = helper.plist_path(home)
    plist.parent.mkdir(parents=True)
    plist.write_bytes(b"<plist/>")
    try:
        entry._start_library_helper(s, home=home)
        assert s.library._background is None  # setup not done yet
        s.library.save_settings(study_mode="books")
        with s.library.catalog.update() as state:
            state["helper"] = {"installed": True, "python": "/old/python"}
        (tmp_path / "library" / "helper").mkdir(parents=True)
        entry._start_library_helper(s, home=home)
        assert s.library._background is None  # the helper does the reading
        assert "library-worker" in (tmp_path / "library" / "helper" / "run.sh").read_text()
        with s.library.catalog.update() as state:
            state["helper"] = {"installed": False, "python": "/old/python"}
        entry._start_library_helper(s, home=home)
        assert s.library._background is not None and s.library._background.is_alive()
    finally:
        s.close()
    s.library._background.join(5)
    assert not s.library._background.is_alive()


def test_worker_rechecks_books_it_was_refused(text_lib):
    library, settings = text_lib
    with library.catalog.update() as state:
        (rec,) = state["books"].values()
        rec["status"] = "access_denied"
    assert _work(library, settings, FakeRun()) == 0  # the file opens now: access was allowed meanwhile
    (rec,) = library.catalog.load()["books"].values()
    assert rec["status"] == "mapped" and _states(library) == ["parsed"] * 3


def test_server_start_notices_a_removed_helper(tmp_path, books_dir):
    """The launcher removed itself (or the student removed the item): no plist → not installed, fallback runs."""
    from ankiplusmcp import __main__ as entry
    from ankiplusmcp.service import Service
    home = tmp_path / "home"
    s = Service(tmp_path / "work", [tmp_path], books_folders=[books_dir], library_root=tmp_path / "library",
                library_settings=tmp_path / "config" / "library-settings.json")
    try:
        s.library.refresh(force=True, wait=None)
        s.library.save_settings(study_mode="books")
        helper.install(s.library.root, home, python="/p", platform="darwin", run=FakeRun())
        assert "tonight" in s.library.status()["message"]
        helper.plist_path(home).unlink()
        entry._start_library_helper(s, home=home)
        assert s.library.catalog.load()["helper"]["installed"] is False
        assert s.library._background is not None and s.library._background.is_alive()
        assert "tonight" not in s.library.status()["message"]
        assert not helper.plist_path(home).exists()  # never re-installed silently
    finally:
        s.close()


def _failing_python(tmp_path, ok: bool):
    stub = tmp_path / "python"
    stub.write_text(f'#!/bin/sh\nif [ "$1" = "-c" ]; then exit {0 if ok else 1}; fi\nexit 0\n')
    stub.chmod(stub.stat().st_mode | stat.S_IEXEC)
    return stub


def test_script_removes_itself_only_after_two_failed_imports(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    calls = tmp_path / "launchctl.log"
    fake = bin_dir / "launchctl"
    fake.write_text(f'#!/bin/sh\necho "$@" >> "{calls}"\n')
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}"}
    root = tmp_path / "library"
    (root / "helper").mkdir(parents=True)
    plist = helper.plist_path(tmp_path)
    plist.parent.mkdir(parents=True)
    plist.write_bytes(b"<plist/>")
    script = root / "helper" / "run.sh"

    def run_once(ok):
        script.write_text(helper.render_script(str(_failing_python(tmp_path, ok)), root, plist))
        subprocess.run(["/bin/sh", str(script)], env=env, check=True, timeout=30)

    run_once(False)
    assert plist.exists() and not calls.exists()
    run_once(True)  # a success resets the count
    assert not helper.import_failures_path(root).exists()
    run_once(False)
    assert plist.exists() and not calls.exists()
    run_once(False)
    assert not plist.exists() and "bootout" in calls.read_text()


class StepClock:
    def __init__(self, step):
        self.t, self.step = 0.0, step

    def __call__(self):
        self.t += self.step
        return self.t


def test_worker_stops_mid_chapter_when_unplugged(text_lib):
    library, settings = text_lib
    run = FakeRun(power=(AC, BATTERY))
    clock = StepClock(20)  # every check moves 20 s on: the throttled power check fires within chapter 1
    out = helper.worker_main(["--library-root", str(library.root)], now=lambda: NIGHT, run=run, platform="linux",
                             settings_path=settings, ocr=lambda page: "", clock=clock)
    assert out == 0
    assert _states(library) == ["mapped"] * 3  # chapter 1 stopped at a page boundary, left to resume
    assert "stop: on battery" in (library.root / "helper" / "worker.log").read_text()


def test_power_checks_are_throttled(text_lib):
    library, settings = text_lib
    run = FakeRun()
    clock = StepClock(0.001)
    helper.worker_main(["--library-root", str(library.root)], now=lambda: NIGHT, run=run, platform="linux",
                       settings_path=settings, ocr=lambda page: "", clock=clock)
    assert _states(library) == ["parsed"] * 3
    assert run.pmset_calls() <= 1 + 3 + 1  # gate, after each chapter, end; none from the per-page checks


def test_budget_minutes():
    assert helper.budget_minutes(datetime(2026, 1, 1, 23, 0), 480, False) == 480
    assert helper.budget_minutes(datetime(2026, 1, 1, 23, 0), 600, True) == 480  # until 07:00, no 3-min cap
    assert helper.budget_minutes(datetime(2026, 1, 1, 6, 30), 480, False) == 30
    assert helper.budget_minutes(datetime(2026, 1, 1, 22, 0), 60, False) == 60
    assert helper.budget_minutes(datetime(2026, 1, 1, 12, 0), 480, True) == 3
    assert helper.budget_minutes(datetime(2026, 1, 1, 12, 0), 480, False) == 0


def test_worker_stops_at_seven(text_lib):
    library, settings = text_lib
    out = helper.worker_main(["--library-root", str(library.root)], now=lambda: datetime(2026, 1, 1, 6, 59, 59),
                             run=FakeRun(), platform="linux", settings_path=settings, ocr=lambda page: "",
                             clock=StepClock(5))
    assert out == 0 and _states(library) == ["mapped"] * 3


def test_successful_setup_stops_the_in_server_fallback(text_lib, tmp_path):
    library, _ = text_lib
    thread = library.start_background(pause=0, idle=0.05)
    library.start_overnight_reading(home=tmp_path, platform="darwin", run=FakeRun(), python="/p")
    thread.join(5)
    assert not thread.is_alive()


def test_server_rescan_keeps_access_denied_from_the_worker(tmp_path, make_book):
    books = tmp_path / "Books"
    books.mkdir()
    make_book(pages=4, toc=[[1, "One", 1], [1, "Two", 3]], body={2: ""}, path=books / "Scan.pdf")
    settings = tmp_path / "s.json"
    server = Library(tmp_path / "library", [books], settings)
    server.refresh(force=True, wait=None)
    worker = Library(tmp_path / "library", [books], settings)

    def denied(path):
        raise PermissionError(1, "Operation not permitted", path)
    worker._open = denied
    worker.ocr = lambda page: "text"
    while worker.parse_next() is not None:
        pass
    server.refresh(force=True, wait=None)  # Claude's own permissions may differ: the rescan must not undo it
    (rec,) = server.catalog.load()["books"].values()
    assert rec["status"] == "access_denied"
    assert messages.access_denied(rec["title"]) in server.status()["needs_you"]


def test_in_server_fallback_rechecks_books_it_was_refused(text_lib):
    library, _ = text_lib
    with library.catalog.update() as state:
        (rec,) = state["books"].values()
        rec["status"] = "access_denied"
    t = library.start_background(pause=0.01, idle=0.05)
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline and _states(library) != ["parsed"] * 3:
        time.sleep(0.05)
    library.stop_background()
    t.join(5)
    (rec,) = library.catalog.load()["books"].values()
    assert rec["status"] == "mapped" and _states(library) == ["parsed"] * 3
