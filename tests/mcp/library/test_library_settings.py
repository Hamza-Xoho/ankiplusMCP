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


def test_merge_roots_unions_books(tmp_path):
    a, b = Path('/a'), Path('/b')
    assert settings.merge_roots(None, []) is None
    assert settings.merge_roots(([a], 'flags'), []) == ([a], 'flags')
    assert settings.merge_roots(([a], 'env'), [b, a]) == ([a, b], 'env')
    assert settings.merge_roots(None, [b], books_origin='flags') == ([b], 'flags')
