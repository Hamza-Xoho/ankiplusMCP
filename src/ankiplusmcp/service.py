"""Composition root; no model calls and no Anki client."""
from pathlib import Path

from .store import Store
from .jobs import Jobs
from .sources import Sources
from .artifacts import Artifacts

from .cards import Cards
from .review import Review
from .payloads import Payloads
from .ledger import Ledger
from .settings import PROFILES, default_library_root, library_settings_path
from .library import Library

class Service(Sources, Artifacts, Cards, Review, Payloads, Ledger):
    def __init__(self, root, source_roots, profile=None, browser='auto', books_folders=(),
                 library_root=None, library_settings=None):
        self.store = Store(root, source_roots)
        books = tuple(dict.fromkeys(Path(p).expanduser().resolve() for p in books_folders))
        if books:  # books are readable as sources too
            self.store.extra_roots = books
            if source_roots is not None: self.store.set_source_roots(source_roots, self.store.source_roots_origin)
        self.profile = profile or PROFILES['default']
        self.browser = browser
        self.jobs = Jobs(self.store)
        self.library = Library(library_root or default_library_root(), list(books),
                               library_settings or library_settings_path())
        if books: self.library.refresh(wait=0)  # map in the background from the start; never blocks

    def close(self):
        self.library.stop_background()
        self.jobs.close()
