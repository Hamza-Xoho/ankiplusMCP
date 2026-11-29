import os
from pathlib import Path
import pytest
from ankiplusmcp import settings


def test_books_flags_beat_env_and_drop_empty(tmp_path):
    env = {'ANKIPLUS_BOOKS_FOLDERS': os.pathsep.join(['', str(tmp_path)])}
    assert settings.configured_books_folders(['', '/b'], env) == [Path('/b')]
    assert settings.configured_books_folders(None, env) == [tmp_path]
    assert settings.configured_books_folders([''], {}) == []


def test_library_settings_missing_means_setup_needed(tmp_path):
    assert settings.load_library_settings(tmp_path/'x.json') is None


def test_library_settings_merge_and_validate(tmp_path):
    p = tmp_path/'s.json'
    s = settings.save_library_settings(p, study_mode='both', conflict_rule='slides')
    s = settings.save_library_settings(p, current_subjects=['Anatomy'])
    assert (s.study_mode, s.conflict_rule, s.current_subjects, s.parser) == ('both', 'slides', ('Anatomy',), 'local')
    with pytest.raises(ValueError): settings.save_library_settings(p, study_mode='cram')
    assert settings.load_library_settings(p).study_mode == 'both'   # a refused change writes nothing


def test_library_settings_rejects_bad_values(tmp_path):
    p = tmp_path/'s.json'
    for bad in ({'conflict_rule': 'x'}, {'parser': 'x'}, {'current_subjects': ['']},
                {'current_subjects': ['a'*61]}, {'current_subjects': ['a']*21}, {'nope': 1}):
        with pytest.raises(ValueError): settings.save_library_settings(p, **bad)
    assert not p.exists()


def test_library_paths_and_root_default():
    assert settings.default_library_root().name == 'library'
    assert settings.library_settings_path().name == 'library-settings.json'


def test_empty_books_flag_falls_back_to_env(tmp_path):
    assert settings.configured_books_folders([''], {'ANKIPLUS_BOOKS_FOLDERS': str(tmp_path)}) == [tmp_path]


def test_extra_roots_keep_resolution_pending_and_append(tmp_path):
    from ankiplusmcp.store import Store
    books = (tmp_path/'books').resolve(); books.mkdir()
    x = (tmp_path/'x').resolve(); x.mkdir()
    store = Store(tmp_path/'w', None); store.extra_roots = (books,)
    assert store.source_roots is None
    store.set_source_roots([x], 'client')
    assert store.source_roots == (x, books) and store.source_roots_origin == 'client'
    store.set_source_roots([x, books], 'client')
    assert store.source_roots == (x, books)
    (books/'b.txt').write_text('hi')
    assert store.source(str(books/'b.txt'))
