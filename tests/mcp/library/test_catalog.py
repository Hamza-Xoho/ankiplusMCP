import os
import time
from pathlib import Path
from types import SimpleNamespace

from ankiplusmcp.library.catalog import (
    DATALESS, Catalog, discover, is_placeholder, sha256_file, title_and_subject,
)


def _pdf(path: Path, data: bytes = b"%PDF-1.4 a") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def test_is_placeholder_reads_flag():
    assert is_placeholder(SimpleNamespace(st_flags=DATALESS))
    assert not is_placeholder(SimpleNamespace(st_flags=0))
    assert not is_placeholder(SimpleNamespace())


def test_sha256_file_streams(tmp_path):
    f = _pdf(tmp_path / "a.pdf", b"x" * (3 * 1024 * 1024 + 5))
    import hashlib
    assert sha256_file(f) == hashlib.sha256(b"x" * (3 * 1024 * 1024 + 5)).hexdigest()


def test_title_and_subject(tmp_path):
    assert title_and_subject(tmp_path / "Anatomy" / "Gray_s--Anatomy.pdf", tmp_path) == ("Gray s Anatomy", "Anatomy")
    assert title_and_subject(tmp_path / "Top.pdf", tmp_path) == ("Top", None)
    assert title_and_subject(tmp_path / "A" / "B" / "x-y.pdf", tmp_path)[1] == "A"


def test_placeholder_is_never_opened(tmp_path):
    (tmp_path / "Anatomy").mkdir(); f = tmp_path / "Anatomy" / "Grays.pdf"; f.write_bytes(b"%PDF-1.4")
    fake = lambda p, **k: SimpleNamespace(**{**{a: getattr(os.stat(p), a) for a in ("st_size", "st_mtime", "st_mode")}, "st_flags": DATALESS})
    opened = []
    cat = Catalog(tmp_path / "lib")
    result = cat.rescan([tmp_path], hasher=lambda p: opened.append(p), stat=fake)
    assert result["not_downloaded"] and not opened
    state = cat.load()
    (key, rec), = state["books"].items()
    assert key == f"path:{f}" and rec["status"] == "not_downloaded" and rec["sha256"] is None
    # a second scan leaves it alone
    again = cat.rescan([tmp_path], hasher=lambda p: opened.append(p), stat=fake)
    assert not opened and again["new"] == []


def test_placeholder_replaced_when_downloaded(tmp_path):
    f = _pdf(tmp_path / "Grays.pdf")
    fake = lambda p, **k: SimpleNamespace(st_size=1, st_mtime=1.0, st_flags=DATALESS)
    cat = Catalog(tmp_path / "lib")
    cat.rescan([tmp_path], stat=fake)
    result = cat.rescan([tmp_path])
    books = cat.load()["books"]
    assert len(result["new"]) == 1 and list(books) == [sha256_file(f)]
    assert books[sha256_file(f)]["status"] == "pending"


def test_slow_folder_times_out(tmp_path):
    def slow(p, **k): time.sleep(5)
    t = time.monotonic(); books, unreachable = discover([tmp_path], budget=.2, stat=slow)
    assert unreachable == [tmp_path] and books == [] and time.monotonic() - t < 1.5


def test_discover_filters_and_reports(tmp_path):
    _pdf(tmp_path / "A" / "one.PDF"); _pdf(tmp_path / "A" / "notes.txt")
    _pdf(tmp_path / "_parse-input" / "x.pdf"); _pdf(tmp_path / ".hid" / "y.pdf")
    _pdf(tmp_path / "A" / "_skip.pdf"); _pdf(tmp_path / "A" / ".dot.pdf")
    books, unreachable = discover([tmp_path])
    assert [Path(b["path"]).name for b in books] == ["one.PDF"] and unreachable == []
    assert set(books[0]) == {"path", "size", "mtime", "placeholder"} and books[0]["placeholder"] is False


def test_underscore_and_hidden_folders_are_skipped(tmp_path):
    _pdf(tmp_path / "_parse-input" / "x.pdf"); _pdf(tmp_path / ".git" / "y.pdf")
    cat = Catalog(tmp_path / "lib")
    result = cat.rescan([tmp_path])
    assert result["new"] == [] and cat.load()["books"] == {}


def test_missing_folder_is_unreachable(tmp_path):
    result = Catalog(tmp_path / "lib").rescan([tmp_path / "nope"])
    assert result["unreachable"] == [str(tmp_path / "nope")]


def test_rescan_rename_keeps_record_edit_reindexes_missing_is_kept(tmp_path):
    books = tmp_path / "books"
    f = _pdf(books / "Anatomy" / "g.pdf", b"%PDF one")
    cat = Catalog(tmp_path / "lib")
    r = cat.rescan([books])
    (bid,) = r["new"]
    assert len(bid) == 12
    state = cat.load()
    assert state["folders"] == [str(books)]
    assert state["books"][sha256_file(f)]["subject"] == "Anatomy"
    # rename
    g = f.rename(books / "Anatomy" / "renamed.pdf")
    r = cat.rescan([books])
    assert r["moved"] == [bid] and r["new"] == []
    assert cat.load()["books"][sha256_file(g)]["path"] == str(g)
    # edit
    (tmp_path / "lib" / "books" / bid).mkdir(parents=True); (tmp_path / "lib" / "books" / bid / "map.json").write_text("{}")
    g.write_bytes(b"%PDF one edited")
    dropped = []
    r = cat.rescan([books], on_drop=dropped.append)
    assert dropped == [bid] and len(r["changed"]) == 1 and r["changed"][0] != bid
    assert not (tmp_path / "lib" / "books" / bid).exists()
    assert bid not in [b["id"] for b in cat.load()["books"].values()]
    new_id = r["changed"][0]
    # delete
    g.unlink()
    r = cat.rescan([books])
    assert r["missing"] == [new_id]
    rec = cat.load()["books"][sha256_file_of(new_id, cat)]
    assert rec["status"] == "missing"
    assert cat.rescan([books])["missing"] == []  # not re-reported


def sha256_file_of(bid, cat):
    return next(k for k, v in cat.load()["books"].items() if v["id"] == bid)


def test_unchanged_book_is_not_rehashed(tmp_path):
    _pdf(tmp_path / "a.pdf")
    cat = Catalog(tmp_path / "lib")
    cat.rescan([tmp_path])
    calls = []
    r = cat.rescan([tmp_path], hasher=lambda p: calls.append(p))
    assert calls == [] and r["new"] == [] and r["changed"] == [] and r["moved"] == []


def test_missing_not_flagged_for_unreachable_folder(tmp_path):
    a = tmp_path / "a"; _pdf(a / "x.pdf")
    cat = Catalog(tmp_path / "lib")
    cat.rescan([a])
    def slow(p, **k): time.sleep(5)
    r = cat.rescan([a], stat=slow, budget=.2)
    assert r["missing"] == [] and r["unreachable"] == [str(a)]
    assert next(iter(cat.load()["books"].values()))["status"] == "pending"


def test_duplicate_copy_is_not_a_move(tmp_path):
    _pdf(tmp_path / "a.pdf"); _pdf(tmp_path / "b.pdf")
    cat = Catalog(tmp_path / "lib")
    r = cat.rescan([tmp_path])
    assert len(r["new"]) == 1
    r = cat.rescan([tmp_path])
    assert r["moved"] == []


def test_save_is_atomic_and_roundtrips(tmp_path):
    cat = Catalog(tmp_path / "lib")
    assert cat.load()["books"] == {}
    s = cat.load(); s["helper"] = {"x": 1}; cat.save(s)
    assert cat.load()["helper"] == {"x": 1}
    assert not list((tmp_path / "lib").glob("*.tmp"))


def test_unreadable_is_retried_and_recovers(tmp_path):
    f = _pdf(tmp_path / "a.pdf")
    cat = Catalog(tmp_path / "lib")
    cat.rescan([tmp_path])
    f.write_bytes(b"%PDF edited")
    calls = []
    def flaky(p):
        calls.append(p)
        if len(calls) == 1:
            raise OSError("denied")
        return sha256_file(p)
    r = cat.rescan([tmp_path], hasher=flaky)
    assert r["unreadable"] == [str(f)]
    assert next(iter(cat.load()["books"].values()))["status"] == "unreadable"
    # same size+mtime as recorded would skip; unreadable must retry anyway
    r = cat.rescan([tmp_path], hasher=flaky)
    assert len(calls) == 2 and r["changed"] and cat.load()["books"][sha256_file(f)]["status"] == "pending"


def test_unreadable_record_with_unchanged_stat_rehashes_and_recovers(tmp_path):
    f = _pdf(tmp_path / "a.pdf")
    cat = Catalog(tmp_path / "lib")
    cat.rescan([tmp_path])
    st = cat.load(); next(iter(st["books"].values()))["status"] = "unreadable"; cat.save(st)
    calls = []
    r = cat.rescan([tmp_path], hasher=lambda p: calls.append(p) or sha256_file(p))
    assert len(calls) == 1 and r["new"] == [] and r["changed"] == []
    assert next(iter(cat.load()["books"].values()))["status"] == "pending"


def test_new_file_that_fails_to_hash_is_reported(tmp_path):
    f = _pdf(tmp_path / "a.pdf")
    def bad(p): raise PermissionError("no")
    r = Catalog(tmp_path / "lib").rescan([tmp_path], hasher=bad)
    assert r["unreadable"] == [str(f)] and r["new"] == []


def test_file_that_became_placeholder_before_hashing_is_not_hashed(tmp_path):
    f = _pdf(tmp_path / "a.pdf")
    real = os.stat(f)
    n = {"c": 0}
    def stat(p, **k):
        if Path(p) == f:
            n["c"] += 1
            return SimpleNamespace(st_size=real.st_size, st_mtime=real.st_mtime,
                                   st_flags=DATALESS if n["c"] > 1 else 0)
        return os.stat(p)
    calls = []
    cat = Catalog(tmp_path / "lib")
    r = cat.rescan([tmp_path], hasher=lambda p: calls.append(p), stat=stat)
    assert calls == [] and len(r["not_downloaded"]) == 1 and r["new"] == []


def test_hash_timeout_marks_unreachable_and_leaves_records(tmp_path):
    f = _pdf(tmp_path / "a.pdf")
    cat = Catalog(tmp_path / "lib")
    cat.rescan([tmp_path])
    before = cat.load()["books"]
    f.write_bytes(b"%PDF edited more")
    t = time.monotonic()
    r = cat.rescan([tmp_path], hasher=lambda p: time.sleep(5), hash_budget=.2)
    assert time.monotonic() - t < 2
    assert r["unreachable"] == [str(f)] and r["changed"] == [] and r["missing"] == []
    assert cat.load()["books"] == before


def test_hashed_record_going_back_online_only_stays_untouched(tmp_path):
    f = _pdf(tmp_path / "a.pdf")
    cat = Catalog(tmp_path / "lib")
    cat.rescan([tmp_path])
    before = cat.load()["books"]
    fake = lambda p, **k: SimpleNamespace(st_size=1, st_mtime=1.0, st_flags=DATALESS)
    calls = []
    r = cat.rescan([tmp_path], hasher=lambda p: calls.append(p), stat=fake)
    assert calls == [] and r["missing"] == [] and r["not_downloaded"] == []
    assert cat.load()["books"] == before


def test_rescan_does_not_overwrite_concurrent_updates(tmp_path):
    _pdf(tmp_path / "a.pdf")
    cat = Catalog(tmp_path / "lib")
    cat.rescan([tmp_path])
    def hasher(p):
        # a worker updates the state while the slow hashing runs
        with cat.update() as st:
            st["helper"] = {"worker": "was here"}
        return sha256_file(p)
    (tmp_path / "b.pdf").write_bytes(b"%PDF b")
    cat.rescan([tmp_path], hasher=hasher)
    assert cat.load()["helper"] == {"worker": "was here"}


def test_update_saves_on_exit_only_without_error(tmp_path):
    cat = Catalog(tmp_path / "lib")
    with cat.update() as st:
        st["helper"] = {"a": 1}
    assert cat.load()["helper"] == {"a": 1}
    try:
        with cat.update() as st:
            st["helper"] = {"a": 2}
            raise RuntimeError
    except RuntimeError:
        pass
    assert cat.load()["helper"] == {"a": 1}


def test_unchanged_duplicate_copy_is_not_rehashed(tmp_path):
    _pdf(tmp_path / "a.pdf"); b = _pdf(tmp_path / "b.pdf")
    cat = Catalog(tmp_path / "lib")
    cat.rescan([tmp_path])
    calls = []

    def counting(p):
        calls.append(Path(p).name)
        return sha256_file(p)
    r = cat.rescan([tmp_path], hasher=counting)
    assert calls == [] and r["new"] == [] and r["moved"] == [] and r["missing"] == []
    assert str(b) in cat.load()["duplicates"]
    _pdf(b, b"%PDF-1.4 other")  # the copy is edited: hashed again, and it is a book of its own now
    os.utime(b, (1, 1))
    r = cat.rescan([tmp_path], hasher=counting)
    assert calls == ["b.pdf"] and len(r["new"]) == 1 and str(b) not in cat.load()["duplicates"]


def test_title_keeps_separators_readable(tmp_path):
    f = tmp_path / "Histology" / "Histology - A Text and Atlas (9th ed.) - Pawlina.pdf"
    assert title_and_subject(f, tmp_path) == ("Histology - A Text and Atlas (9th ed.) - Pawlina", "Histology")
    assert title_and_subject(tmp_path / "Robbins  –  Basic_Pathology_ -11e.pdf", tmp_path)[0] == \
        "Robbins – Basic Pathology - 11e"
    assert title_and_subject(tmp_path / "-Netter-Atlas-.pdf", tmp_path)[0] == "Netter Atlas"


def test_rescan_tidies_titles_of_unchanged_books(tmp_path):
    _pdf(tmp_path / "Histology - Pawlina.pdf")
    cat = Catalog(tmp_path / "lib")
    cat.rescan([tmp_path])
    with cat.update() as state:
        (rec,) = state["books"].values()
        rec["title"] = "Histology   Pawlina"  # written by an older version
    cat.rescan([tmp_path])
    (rec,) = cat.load()["books"].values()
    assert rec["title"] == "Histology - Pawlina"
