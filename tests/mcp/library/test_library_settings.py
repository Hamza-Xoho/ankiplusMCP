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


@pytest.mark.parametrize('content', ['{not json', '["a list"]', '{"study_mode": "sometimes"}', '\x00\xff'])
def test_corrupt_settings_file_is_overwritten_on_save(tmp_path, content, caplog):
    p = tmp_path/'cfg'/'library-settings.json'
    p.parent.mkdir()
    p.write_text(content, encoding='utf-8')
    s = settings.save_library_settings(p, study_mode='books')
    assert s.study_mode == 'books' and s.conflict_rule is None
    assert settings.load_library_settings(p).study_mode == 'books'
    assert 'library settings' in caplog.text.lower()


def test_corrupt_settings_file_does_not_block_setup_or_leak_a_path(tmp_path):
    from ankiplusmcp.library import Library
    p = tmp_path/'cfg'/'library-settings.json'
    p.parent.mkdir()
    p.write_text('{not json', encoding='utf-8')
    lib = Library(tmp_path/'lib', [], p)
    assert lib.status()['setup_needed'] is True
    st = lib.save_settings(study_mode='slides')
    assert st['setup_needed'] is False and st['settings']['conflict_rule'] == 'slides'
    with pytest.raises(ValueError) as err:
        settings.save_library_settings(p, study_mode='sometimes')
    assert str(tmp_path) not in str(err.value)


def test_unexpanded_host_placeholder_is_not_a_books_folder(tmp_path):
    assert settings.configured_books_folders(['${user_config.books_folders}'], {}) == []
    env = {'ANKIPLUS_BOOKS_FOLDERS': os.pathsep.join(['${user_config.books_folders}', str(tmp_path)])}
    assert settings.configured_books_folders(None, env) == [tmp_path]
    assert settings.configured_books_folders(['${x}', '/b'], {}) == [Path('/b')]
    assert settings.configured_books_folders(['/b/${x}'], {}) == [Path('/b/${x}')]  # only a whole placeholder


def test_a_plugin_passes_folder_lists_joined_with_commas(tmp_path):
    plugin = {'ANKIPLUSMCP_INSTALL': 'plugin'}
    a, b = tmp_path/'a', tmp_path/'b, c'
    a.mkdir(); b.mkdir()
    env = {**plugin, 'ANKIPLUS_SOURCE_ROOTS': f'{a},{b}', 'ANKIPLUS_BOOKS_FOLDERS': ''}
    assert settings.configured_source_roots(None, env) == ([a, b], 'env')  # 'b, c' is one folder
    assert settings.configured_source_roots(None, {**plugin, 'ANKIPLUS_SOURCE_ROOTS': f'{a}, /x'}) == ([a, Path('/x')], 'env')
    assert settings.configured_source_roots(None, {**plugin, 'ANKIPLUS_SOURCE_ROOTS': str(b)}) == ([b], 'env')
    assert settings.configured_source_roots(None, env | {'ANKIPLUS_SOURCE_ROOTS': ''}) is None
    assert settings.configured_books_folders(None, env) == []
    assert settings.configured_books_folders(None, {**plugin, 'ANKIPLUS_BOOKS_FOLDERS': f'{a}, ~/x'}) == [a, Path.home()/'x']
    # other installs keep os.pathsep only
    assert settings.configured_source_roots(None, {'ANKIPLUS_SOURCE_ROOTS': f'{a},{b}'}) == ([Path(f'{a},{b}')], 'env')
