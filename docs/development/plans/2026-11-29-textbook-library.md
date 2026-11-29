# Textbook Library Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let Claude use a student's own textbook PDFs through AnkiPlus: a quick map of every book at once, keyword search, bounded section reads, a resumable overnight parse on macOS, and guidance for slides mode and book mode.

**Architecture:** A new `ankiplusmcp.library` package owns the library. Tier 1 (discover → hash → map → index the text layer) runs in-process on every scan and is fast. Tier 2 (per-chapter parse: OCR for pages without usable text, refined headings) runs from a queue, either in a `launchd` helper (`ankiplusmcp library-worker`) or on demand inside the server. Server and helper share one on-disk library (JSON state + SQLite FTS5) guarded by file locks. New MCP tools sit beside the existing ones in `server.py`; the companion skill gets a `textbook-library` reference.

**Tech Stack:** Python 3.12, PyMuPDF, sqlite3 FTS5 (stdlib), filelock, platformdirs, existing OCR (`cards.extract.ocr.page_words`), launchd/`pmset`/`caffeinate` on macOS; Node launcher (`launcher/`) for `init --books`.

**Spec:** `docs/development/specs/2026-11-29-textbook-library-design.md`

## Global Constraints

- macOS is the target for the helper; every other part must import and run (and test) on Linux. Helper functions take injectable `run`/`platform` arguments so tests never call `launchctl`.
- Readable folders come only from the host: `--books` flags, `ANKIPLUS_BOOKS_FOLDERS`, the `.mcpb` "Books folder" field, or `init --books`. No tool may add a readable folder at runtime.
- Books are read-only. Never write next to a book, never trigger a Google Drive download (do not open a file whose `st_flags & 0x40000000` (SF_DATALESS) is set).
- Nothing is uploaded; no network imports in `ankiplusmcp.library`.
- Every tool result stays under the existing 64,000-character limit; text reads default to 12,000 chars, max 24,000, with `next_offset`, like `read_source`.
- Student-facing text (`message` fields, error `message`/`remedy` from library tools) is plain sentences with at most one action: no codes, hashes, paths of internal files or stack traces. Codes stay in the `code` field and logs.
- Do not touch `src/cards/`, `.codex/`, `.agents/`, `.claude/`, the legacy `/anki2` pipeline, or any repo outside this one.
- Do not add Anki connection code. Keep `package.json` and `pyproject.toml` versions equal (no version bump in this plan).
- After editing `skills/ankiplusmcp/`, run `python scripts/sync_companion.py`.
- Tests for the server go in `tests/mcp/`; new library unit tests go in `tests/mcp/library/`. Build PDF fixtures in code with PyMuPDF (no binary fixtures, no copyrighted text).
- Baseline before this plan: `tests/mcp` = 89 passed, 1 failed (`test_export_figures_ocr_and_meter`, needs Tesseract; pre-existing).

## Review Focus

1. **A book that is a cloud-only Drive placeholder or whose folder hangs.** Expect: marked "not downloaded" with the Finder fix, never read, and the scan returns within its time budget (Task 4 tests `test_placeholder_is_never_opened`, `test_slow_folder_times_out`).
2. **A book renamed, moved, replaced with a new edition, or temporarily missing.** Expect: rename keeps the index, edit re-indexes, missing is marked not deleted (Task 4 `test_rescan_*`).
3. **A scanned book with letter-spaced text and almost no bookmarks (Gray's-like).** Expect: repaired words are searchable in tier 1 and detected headings fill the map (Tasks 2, 3).
4. **Server and helper touching the same chapter at once, or a parse killed mid-chapter.** Expect: one parses, the other skips; a killed run resumes at the unfinished chapter with no half-written chapter marked parsed (Task 7 `test_chapter_lock_excludes_second_parser`, `test_interrupted_chapter_resumes`).
5. **A query that matches thousands of pages, or a section spanning 300 pages.** Expect: bounded, paginated results under the result limit (Task 6 `test_search_is_bounded`, `test_read_section_paginates`).

---

## File Structure

```
src/ankiplusmcp/library/__init__.py      exports Library
src/ankiplusmcp/library/textclean.py     page text extraction, quality check, letter-spacing repair
src/ankiplusmcp/library/pdfmap.py        bookmarks, detected headings, printed-page mapping, captions
src/ankiplusmcp/library/catalog.py       discovery, placeholders, hashing, library.json state, rescan
src/ankiplusmcp/library/index.py         SQLite FTS5 index
src/ankiplusmcp/library/parse.py         tier-2 chapter parse, queue order, chapter locks
src/ankiplusmcp/library/library.py       Library facade used by the server and the worker
src/ankiplusmcp/library/helper.py        LaunchAgent install/remove, power/quiet-hours checks, worker main
src/ankiplusmcp/library/messages.py      plain-language sentences
src/ankiplusmcp/settings.py              + books folders, library root, library settings file
src/ankiplusmcp/service.py               + self.library
src/ankiplusmcp/server.py                + library tools, capabilities.library
src/ankiplusmcp/__main__.py              + --books/--library-root, `library-worker` command
mcpb/manifest.json                       + books_folders user_config, --books arg
launcher/lib/init.mjs                    + --books flag; uninstall removes the LaunchAgent
skills/ankiplusmcp/references/textbook-library.md   + guidance (synced to src/ankiplusmcp/companion)
docs/students.md, CHANGELOG.md           + student-facing section and changelog line
```

On-disk layout under the library root (default `platformdirs.user_data_path('ankiplusmcp')/'library'`):

```
library.json                 {"version":1,"folders":[...],"books":{<sha256>:Book},"helper":{...}}
index.sqlite                 FTS index (WAL mode)
books/<id>/map.json          {"headings":[...],"page_map":[...],"captions":[...]}
books/<id>/.ch-<n>.lock      chapter parse lock
.worker.lock                 singleton lock for the worker
```

`<id>` is the first 12 hex chars of the book's sha256. Book record:
`{"id","sha256","path","size","mtime","title","subject","pages","status","text_quality","chapters":[{"n","title","pdf_start","pdf_end","state","reason"?}],"needs_parse":[pdf pages]}`
with `status ∈ {"mapped","not_downloaded","missing","unreadable","access_denied"}`, `state ∈ {"mapped","parsed","failed"}`.

---

### Task 1: Settings, flags and the library root

**Files:**
- Modify: `src/ankiplusmcp/settings.py`
- Modify: `src/ankiplusmcp/__main__.py`
- Test: `tests/mcp/library/test_library_settings.py`

**Interfaces:**
- Produces:
  - `settings.BOOKS_ENV = 'ANKIPLUS_BOOKS_FOLDERS'`, `settings.LIBRARY_ROOT_ENV = 'ANKIPLUS_LIBRARY_ROOT'`
  - `settings.configured_books_folders(flags: list[str] | None, env) -> list[Path]` — flags win; empty strings dropped (the `.mcpb` host may pass an empty optional field); env split on `os.pathsep`.
  - `settings.default_library_root() -> Path` = `user_data_path(APP)/'library'`
  - `settings.library_settings_path() -> Path` = `user_config_path(APP)/'library-settings.json'`
  - `@dataclass(frozen=True) LibrarySettings(study_mode: str|None=None, conflict_rule: str|None=None, current_subjects: tuple[str,...]=(), parser: str='local')`
  - `settings.load_library_settings(path: Path) -> LibrarySettings | None` (None when the file does not exist = setup needed)
  - `settings.save_library_settings(path: Path, **changes) -> LibrarySettings` — merges into the stored settings, validates, writes atomically.
  - Allowed values: `study_mode ∈ {'slides','books','both'}`, `conflict_rule ∈ {'slides','book','ask'}`, `parser ∈ {'local','llamaparse'}`, `current_subjects` = list of ≤ 20 non-empty strings ≤ 60 chars.
  - `serve` gains `--books` (`action='extend', nargs='*'`) and `--library-root` (default env, then `default_library_root()`); books folders are appended to the source roots (union) and passed to `Service(..., books_folders=..., library_root=...)` (Task 6 adds those parameters; until then pass nothing).

- [ ] **Step 1: Write the failing tests**

```python
def test_books_flags_beat_env_and_drop_empty(tmp_path):
    env={'ANKIPLUS_BOOKS_FOLDERS': os.pathsep.join(['',str(tmp_path)])}
    assert settings.configured_books_folders(['', '/b'], env)==[Path('/b')]
    assert settings.configured_books_folders(None, env)==[tmp_path]
    assert settings.configured_books_folders([''], {})==[]

def test_library_settings_missing_means_setup_needed(tmp_path):
    assert settings.load_library_settings(tmp_path/'x.json') is None

def test_library_settings_merge_and_validate(tmp_path):
    p=tmp_path/'s.json'
    s=settings.save_library_settings(p, study_mode='both', conflict_rule='slides')
    s=settings.save_library_settings(p, current_subjects=['Anatomy'])
    assert (s.study_mode, s.conflict_rule, s.current_subjects, s.parser)==('both','slides',('Anatomy',),'local')
    with pytest.raises(ValueError): settings.save_library_settings(p, study_mode='cram')
    assert settings.load_library_settings(p).study_mode=='both'   # a refused change writes nothing
```

- [ ] **Step 2:** Run `.venv/bin/python -m pytest -q tests/mcp/library/test_library_settings.py` → FAIL (AttributeError).
- [ ] **Step 3:** Implement the interfaces above in `settings.py` and the two flags in `__main__.serve` (store JSON with `cards.common.files.atomic_write`).
- [ ] **Step 4:** Run the test file and `tests/mcp/test_settings.py` → PASS.
- [ ] **Step 5:** Commit `feat(library): books folders, library root and library settings`.

---

### Task 2: Page text, quality check and letter-spacing repair

**Files:**
- Create: `src/ankiplusmcp/library/__init__.py` (empty for now), `src/ankiplusmcp/library/textclean.py`
- Test: `tests/mcp/library/test_textclean.py`

**Interfaces:**
- Produces:
  - `spaced_ratio(text: str) -> float` — share of alphabetic tokens of length 1–2 among alphabetic tokens (0.0 for no tokens).
  - `quality(text: str) -> str` → `'none'` (fewer than 40 non-space chars), `'spaced'` (`spaced_ratio > 0.30`), else `'good'`.
  - `resegment_page(page) -> str` — rebuilds the page text from `page.get_text('rawdict')` characters, inserting a space only where the horizontal gap between consecutive chars on a line exceeds `0.25 × font size` (and a newline between lines). This is the ClearScan repair.
  - `page_text(page) -> tuple[str, str]` → `(text, origin)`: text-layer text via `page.get_text('text', sort=True)`; if `quality == 'spaced'`, use `resegment_page`; if that is `'good'` origin is `'repaired'`, else `'layer'` kept as is; if `quality == 'none'` return `('', 'none')`.
  - `strip_page_number_lines(text: str) -> str` — drop lines that are only a 1–4 digit number (the printed page number) so they do not pollute snippets.

- [ ] **Step 1: Write the failing tests**

```python
def test_quality_classes():
    assert quality('') == 'none'
    assert quality('T E M PORAL A N D  IN F RA T EM P O RAL F OSS AE '*3) == 'spaced'
    assert quality('The pharynx is a musculofascial half-cylinder that links the oral and nasal cavities.')=='good'

def test_resegment_repairs_letter_spaced_layer(tmp_path):
    # Each letter drawn as its own text insertion with tight gaps; words separated by a wide gap.
    page = spaced_pdf_page(tmp_path, ['TEMPORAL','AND','INFRATEMPORAL','FOSSAE'])   # helper in the test file
    text, origin = page_text(page)
    assert origin == 'repaired' and 'TEMPORAL AND INFRATEMPORAL FOSSAE' in text

def test_good_page_is_unchanged_and_none_is_flagged(tmp_path):
    ...  # a normal insert_text page gives origin 'layer'; a blank page gives ('','none')

def test_strip_page_number_lines():
    assert strip_page_number_lines('Pharynx\n1042\nnext') == 'Pharynx\nnext'
```

`spaced_pdf_page` inserts each char with `page.insert_text((x,y), ch, fontsize=12)` advancing `x` by `pymupdf.get_text_length(ch,fontsize=12)+0.5` inside a word and `+8` between words, so the plain extractor yields spaced output (assert `quality(page.get_text()) == 'spaced'` first, so the fixture really reproduces the problem; if PyMuPDF joins the chars, insert a literal space between letters instead, which is what ClearScan does).

- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Run → PASS.
- [ ] **Step 5:** Commit `feat(library): text-layer quality check and letter-spacing repair`.

---

### Task 3: The book map (headings, printed pages, captions)

**Files:**
- Create: `src/ankiplusmcp/library/pdfmap.py`
- Test: `tests/mcp/library/test_pdfmap.py`

**Interfaces:**
- Consumes: `textclean.page_text`.
- Produces:
  - `Heading = dict(id:str, level:int, title:str, pdf_page:int, end_page:int, source:'bookmark'|'detected')` — `pdf_page` 1-based; `end_page` = last page before the next heading of the same or higher level (book end for the last).
  - `bookmark_headings(doc) -> list[Heading]` from `doc.get_toc(simple=True)`; drop entries with invalid pages; ids `h0..hN` in order.
  - `detect_headings(doc, pages: range, texts: dict[int,str]|None=None) -> list[Heading]` — font-size based: body size = most common span size (by char count) over the pages; a line is a heading when its max span size ≥ `1.2 × body`, it has 3–90 chars, contains a letter, and is not repeated on ≥ 30 % of sampled pages (running headers). Levels: distinct heading sizes ranked descending → 1, 2, 3 (max 3).
  - `sparse(doc, toc) -> bool` = `len(toc) < doc.page_count / 20`.
  - `build_headings(doc) -> list[Heading]` — bookmarks; when sparse, merge detected headings as children of the bookmark that contains them (level = bookmark level + detected level), ids renumbered in page order.
  - `page_map(doc) -> list[dict(pdf_start:int, pdf_end:int, offset:int)]` — if the PDF has page labels (`page.get_label()` numeric), use them; else, per page, the digit-only lines in the top or bottom 10 % of the page height (`get_text('blocks')`) give candidate `offset = pdf_page - printed`; keep offsets confirmed by ≥ 3 pages, then merge runs into ranges (a range ends where the confirmed offset changes).
  - `printed_page(page_map, pdf_page: int) -> int|None` and `pdf_page_for(page_map, printed: int) -> int|None`.
  - `captions(doc, texts: dict[int,str]) -> list[dict(label:str, text:str, pdf_page:int)]` — lines matching `^(?:Fig(?:ure)?\.?)\s*(\d+[.\-–]\d+[A-Za-z]?)\s*(.*)` (case-insensitive), text truncated to 200 chars, de-duplicated by label keeping the first.
  - `chapters(headings, page_count) -> list[dict(n, title, pdf_start, pdf_end)]` — level-1 headings; when there are none, or a level-1 span exceeds 120 pages, split into ~50-page chunks titled `"Pages a–b"` (inside the spanning heading, `"<title> (pages a–b)"`).

- [ ] **Step 1: Write the failing tests** (fixture `make_book(tmp_path, ...)` in `tests/mcp/library/conftest.py` builds a PDF with: N pages; optional TOC via `doc.set_toc`; headings drawn at fontsize 20/16 and body at 10; printed numbers drawn at the page bottom as `pdf_page - offset`; a caption line "Fig. 8.12 The pharyngeal constrictors").

```python
def test_bookmarks_give_headings_with_end_pages(make_book):
    doc=make_book(pages=30, toc=[[1,'Head and neck',3],[2,'Pharynx',10],[1,'Thorax',20]])
    h=build_headings(doc)
    assert [(x['title'],x['pdf_page'],x['end_page'],x['level']) for x in h]==[('Head and neck',3,19,1),('Pharynx',10,19,2),('Thorax',20,30,1)]

def test_sparse_bookmarks_are_filled_from_font_sizes(make_book):
    doc=make_book(pages=60, toc=[[1,'Head and neck',1]], drawn_headings={5:('Pharynx',20),9:('Larynx',20),12:('Muscles',16)})
    titles=[(x['title'],x['level'],x['source']) for x in build_headings(doc)]
    assert ('Pharynx',2,'detected') in titles and ('Muscles',3,'detected') in titles

def test_printed_page_mapping_from_footer_digits(make_book):
    doc=make_book(pages=40, printed_offset=28, printed_from=5)
    m=page_map(doc)
    assert printed_page(m,30)==2 and pdf_page_for(m,2)==30 and printed_page(m,2) is None

def test_captions_and_chunked_chapters(make_book): ...
    # caption label '8.12' on its page; a 300-page book without bookmarks → chapters of ~50 pages
```

- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Run → PASS.
- [ ] **Step 5:** Commit `feat(library): book map from bookmarks, detected headings, printed pages and captions`.

---

### Task 4: Catalog: discovery, placeholders, hashing and rescans

**Files:**
- Create: `src/ankiplusmcp/library/catalog.py`
- Test: `tests/mcp/library/test_catalog.py`

**Interfaces:**
- Produces:
  - `DATALESS = 0x40000000`
  - `is_placeholder(st) -> bool` = `bool(getattr(st,'st_flags',0) & DATALESS)`
  - `discover(folders: list[Path], budget: float = 10.0, stat=os.stat) -> tuple[list[dict(path, size, mtime, placeholder)], list[Path]]` — recursive `*.pdf` (case-insensitive), skipping names starting with `.` or `_` (e.g. Hamza's `_parse-input`), run in a worker thread; folders not finished within `budget` seconds are returned in the second list (unreachable).
  - `title_and_subject(path: Path, folder: Path) -> tuple[str,str|None]` — title = stem with `_`/`-` runs turned into spaces; subject = first folder component under the books folder, or None.
  - `class Catalog(root: Path)`: `load() -> dict`, `save(state)` (atomic, under `FileLock(root/'library.lock')`), `rescan(folders, hasher=sha256_file, open_doc=pymupdf.open) -> dict(new:list[id], changed:list[id], moved:list[id], missing:list[id], not_downloaded:list[id], unreachable:list[str])`.
  - Rescan rules (spec §6.6): same path + same size + same mtime → untouched (no hash); otherwise hash; hash known at another path → path updated (`moved`); hash unknown → `new` (record created with `status='mapped'` only after Task 6's mapper runs; catalog sets `status='pending'`); a known path whose hash changed → old record removed (and its `books/<id>` dir and index rows via a callback `on_drop(id)`), new record `changed`; a known book whose path is gone and not seen elsewhere → `status='missing'` (kept); placeholder → `status='not_downloaded'`, never hashed or opened (record keyed `path:<path>` until downloaded).
  - `sha256_file(path) -> str` streams 1 MiB blocks.

- [ ] **Step 1: Write the failing tests**

```python
def test_placeholder_is_never_opened(tmp_path):
    (tmp_path/'Anatomy').mkdir(); f=tmp_path/'Anatomy'/'Grays.pdf'; f.write_bytes(b'%PDF-1.4')
    fake=lambda p,**k: SimpleNamespace(**{**{a:getattr(os.stat(p),a) for a in ('st_size','st_mtime','st_mode')},'st_flags':DATALESS})
    opened=[]
    result=Catalog(tmp_path/'lib').rescan([tmp_path], hasher=lambda p: opened.append(p), stat=fake)
    assert result['not_downloaded'] and not opened

def test_slow_folder_times_out(tmp_path):
    def slow(p,**k): time.sleep(5)
    t=time.monotonic(); books,unreachable=discover([tmp_path], budget=.2, stat=slow)
    assert unreachable==[tmp_path] and time.monotonic()-t<1.5

def test_rescan_rename_keeps_record_edit_reindexes_missing_is_kept(tmp_path): ...
    # 1st scan: new; rename file: moved (same id); append bytes: changed (old id dropped, on_drop called); delete: missing, record still present
def test_unchanged_book_is_not_rehashed(tmp_path): ...
def test_underscore_and_hidden_folders_are_skipped(tmp_path): ...
```

`discover` and `rescan` accept `stat=` (default `os.stat`) so the placeholder and timeout cases are testable on Linux.

- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Run → PASS.
- [ ] **Step 5:** Commit `feat(library): catalog with placeholder detection and hash-keyed rescans`.

---

### Task 5: Full-text index

**Files:**
- Create: `src/ankiplusmcp/library/index.py`
- Test: `tests/mcp/library/test_index.py`

**Interfaces:**
- Produces `class Index(path: Path)` (opens sqlite with `timeout=30`, `journal_mode=WAL`; one connection per call, so threads and the worker process can share the file):
  - Schema: `pages(book TEXT, pdf_page INT, origin TEXT, text TEXT, PRIMARY KEY(book,pdf_page))`; `fts USING fts5(text, kind UNINDEXED, book UNINDEXED, ref UNINDEXED, pdf_page UNINDEXED, tokenize='unicode61 remove_diacritics 2')`.
  - `replace_pages(book: str, rows: list[tuple[int,str,str]])` — `(pdf_page, origin, text)`; deletes and re-inserts those pages in `pages` and `fts` (kind `'page'`) in one transaction.
  - `replace_map(book: str, headings: list[Heading], captions: list[dict])` — kind `'heading'` (ref = heading id) and `'caption'` (ref = label).
  - `drop_book(book: str)`.
  - `pages(book: str, first: int, last: int) -> list[dict(pdf_page, origin, text)]`.
  - `search(query: str, book: str|None, offset: int, limit: int) -> tuple[list[dict(kind, book, ref, pdf_page, snippet)], int]` — the query is turned into an FTS expression by quoting each word (`"word"`, so user punctuation never raises a syntax error) and AND-ing them; order: headings, then captions, then pages, each by `bm25`; snippet via `snippet(fts,0,'**','**','…',12)`; total via a `count(*)` capped at 1000.

- [ ] **Step 1: Write the failing tests**

```python
def test_search_orders_headings_first_and_quotes_input(tmp_path):
    ix=Index(tmp_path/'i.sqlite')
    ix.replace_map('b1',[{'id':'h3','title':'Pharynx','pdf_page':10,'level':2}],[])
    ix.replace_pages('b1',[(11,'layer','The pharynx is supplied by the vagus.')])
    hits,total=ix.search('pharynx',None,0,10)
    assert [h['kind'] for h in hits]==['heading','page'] and total==2
    assert ix.search('vagus (CN X)',None,0,10)==([],0)   # punctuation is quoted, never an FTS syntax error
    assert ix.search('"',None,0,10)==([],0)

def test_replace_pages_is_idempotent_and_drop_book_clears(tmp_path): ...
def test_search_is_bounded(tmp_path):
    ix=Index(tmp_path/'i.sqlite'); ix.replace_pages('b',[(n,'layer','cell '*50) for n in range(1,3001)])
    hits,total=ix.search('cell',None,0,20); assert len(hits)==20 and total==1000
```

- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Run → PASS.
- [ ] **Step 5:** Commit `feat(library): SQLite FTS5 index for headings, captions and page text`.

---

### Task 6: Library facade (tier 1) and the read tools

**Files:**
- Create: `src/ankiplusmcp/library/library.py`, `src/ankiplusmcp/library/messages.py`
- Modify: `src/ankiplusmcp/library/__init__.py` (export `Library`), `src/ankiplusmcp/service.py`, `src/ankiplusmcp/server.py`, `src/ankiplusmcp/__main__.py`
- Test: `tests/mcp/library/test_library.py`, `tests/mcp/test_protocol.py` (tool list)

**Interfaces:**
- Consumes: Tasks 1–5.
- Produces `class Library(root: Path, folders: list[Path], settings_path: Path)`:
  - `refresh() -> dict` — `Catalog.rescan`, then for each new/changed book: open, `page_text` every page, `build_headings`, `page_map`, `captions`, `chapters`, write `books/<id>/map.json`, `Index.replace_map` + `replace_pages` (pages with origin `'none'` go to `needs_parse`), set `status='mapped'`, `text_quality` = `'good'` if < 10 % of pages need parse, `'spaced'` if any page was repaired, else `'partial'`. Called at most once per 30 s (cheap stat check); `refresh(force=True)` ignores that.
  - `status() -> dict(setup_needed: bool, settings: dict|None, folders: list[str], books: list[dict(book, title, subject, pages, status, chapters_parsed, chapters_total, searchable)], message: str, needs_you: list[str])`.
  - `resolve_book(book: str) -> dict` — accepts a book id, or a case-insensitive substring of the title (`"gray"`); ambiguous or unknown → `DomainError('BOOK', <plain sentence listing up to 5 titles>, 'Use one of these titles or the book id from library_status.')`.
  - `map(book: str, section: str|None, depth: int, offset: int, limit: int) -> dict(book, title, headings: list[dict(id, level, title, pdf_page, printed, parsed)], total, next_offset)` — subtree of `section` (a heading id) to `depth` levels below it; whole book when None.
  - `search(query: str, book: str|None, offset: int, limit: int) -> dict(hits: list[dict(book, title, section_path, pdf_page, printed, kind, snippet)], total, next_offset)` — `section_path` = titles of the enclosing headings joined with ` › `.
  - `read(book: str, section: str|None, pages: str|None, offset: int, limit: int) -> dict(book, title, section_path, pdf_pages: [first,last], printed_pages: [first,last]|None, text, total_chars, next_offset, missing_pages: list[int], parsing: bool, message?: str)` — `section` heading id, or `pages` as printed pages `"1040-1052"` (prefix `pdf:` for PDF pages). Text = each page's text with a marker line `[p. <printed>]` (or `[pdf p. N]` when unmapped) before it; when reading a section, the first page is trimmed to start at the heading title and the last page trimmed before the next heading's title (case- and whitespace-insensitive match; if not found, keep the whole page). Over 300 pages → `DomainError('RANGE', 'That section is <n> pages long. Pick a smaller part from its sub-headings.', 'Call library_map on it.')`.
  - Missing pages (origin `'none'`, not yet parsed) set `missing_pages`; Task 7 adds the on-demand parse.
- `messages.py` holds every student-facing sentence as a function, e.g. `ready(n_books, n_pages)`, `not_downloaded(title)`, `unreachable(folder)`, `no_folder()`, `setup_needed()`, `parsing_now(title, first, last)`. Exact copy for the spec's examples:
  - `not_downloaded`: `"Google Drive hasn't downloaded {title} onto this Mac yet. In Finder, right-click the Books folder and choose Make available offline, then ask me again."`
  - `ready`: `"Your {n} books are ready to search."` (+ `" I'll read them properly tonight while your laptop is charging."` when any chapter is still unparsed and the helper is installed).
- `Service(root, source_roots, profile=None, browser='auto', books_folders=(), library_root=None, library_settings=None)` builds `self.library` (library root default `settings.default_library_root()`, settings path default `settings.library_settings_path()`).
- New tools in `server.API` (all read-only, added to `read_only`): `library_status()`, `library_map(book, section=None, depth=2 (1–4), offset=0, limit=100 (1–300))`, `search_library(query (1–200 chars), book=None, offset=0, limit=20 (1–50))`, `read_section(book, section=None, pages=None, offset=0, limit=12000 (1–24000))`. Each calls `library.refresh()` first. `capabilities()` gains `'library': {'books': n, 'setup_needed': bool}` (no refresh, reads state only).

- [ ] **Step 1: Write the failing tests** (use `make_book` from Task 3, several books in two subject folders)

```python
def test_refresh_maps_and_search_finds_section(lib):
    st=lib.status(); assert st['books'][0]['status']=='mapped' and st['setup_needed'] is True
    hits=lib.search('pharynx',None,0,20)['hits']
    assert hits[0]['kind']=='heading' and hits[0]['section_path'].endswith('Pharynx') and hits[0]['printed']==hits[0]['pdf_page']-28

def test_read_section_trims_to_heading_and_marks_printed_pages(lib): ...
def test_read_section_paginates(lib): ...   # limit=500 → next_offset; second call continues
def test_resolve_book_by_title_fragment_and_ambiguity(lib): ...
def test_setup_needed_until_settings_saved(lib): ...
def test_tools_are_listed_and_read_only(): ...  # via create_server(...).list_tools()
```

- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Run `tests/mcp` → new tests PASS; baseline unchanged (89 + new pass, 1 pre-existing failure).
- [ ] **Step 5:** Commit `feat(library): tier-1 library with map, search and section reads`.

---

### Task 7: Tier-2 chapter parse, queue and on-demand parsing

**Files:**
- Create: `src/ankiplusmcp/library/parse.py`
- Modify: `src/ankiplusmcp/library/library.py`
- Test: `tests/mcp/library/test_parse.py`

**Interfaces:**
- Consumes: `textclean.page_text`, `pdfmap.detect_headings`, `Index.replace_pages`, `Catalog`.
- Produces:
  - `parse_chapter(library, book_id: str, n: int, ocr=default_ocr, cancel=lambda: False) -> bool` — under a non-blocking `FileLock(books/<id>/.ch-<n>.lock)`; returns False if locked elsewhere. For each page in the chapter: keep tier-1 text when origin is `'layer'`/`'repaired'` and quality `'good'`; otherwise OCR it (`ocr(page) -> str`, default rasterises at 200 dpi and joins `cards.extract.ocr.page_words` lines) with origin `'ocr'`. Writes pages with one `replace_pages` call, then marks the chapter `parsed` in `library.json` (last step: a crash before it leaves the chapter `mapped`). Failures mark `failed` with a plain `reason` and do not raise.
  - `queue(state, settings: LibrarySettings, wanted: list[tuple[str,int]]) -> list[tuple[str,int]]` — unparsed, not-failed chapters of books with `status=='mapped'`, ordered: `wanted` first (in order), then books whose `subject` is in `current_subjects` (in that order), then the rest by ascending page count (largest books last).
  - `Library.want(book_id, chapters: list[int])` — persists wanted chapters in `library.json['wanted']` (so the helper honours them too).
  - `Library.parse_next(cancel) -> tuple[str,int]|None` — takes the first queue item, `parse_chapter`, returns it (None when empty).
  - `Library.read` change: if the range has missing pages, call `want` for their chapters and start a single daemon thread (`self._ondemand`, one at a time) that runs `parse_chapter` for them; return available text plus `parsing: True` and `message = parsing_now(...)` ("I'm reading pages 1040–1052 of Gray's now. Ask me again in a minute or two.").
  - `Library.status` gains per-book `chapters_parsed` from chapter states.

- [ ] **Step 1: Write the failing tests**

```python
def test_chapter_parse_ocrs_only_pages_without_text(lib_with_blank_pages):
    calls=[]; ok=parse_chapter(lib,bid,1,ocr=lambda p: calls.append(p.number) or 'Constrictor muscles')
    assert ok and calls==[blank_page_index] and lib.search('constrictor',None,0,5)['total']==1

def test_chapter_lock_excludes_second_parser(lib):
    with FileLock(lib.root/'books'/bid/'.ch-1.lock'): assert parse_chapter(lib,bid,1) is False

def test_interrupted_chapter_resumes(lib):
    # ocr raises KeyboardInterrupt on the 2nd page → chapter state stays 'mapped'; next parse_next() picks it again and finishes
def test_queue_order_wanted_then_current_subjects_then_small_books(): ...
def test_read_section_with_missing_pages_starts_on_demand_parse(lib_with_blank_pages): ...
    # returns parsing=True + message; after joining lib._ondemand, a second read has no missing_pages
```

- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Run → PASS.
- [ ] **Step 5:** Commit `feat(library): resumable per-chapter parse with on-demand priority`.

---

### Task 8: Book figures

**Files:**
- Modify: `src/ankiplusmcp/library/library.py`, `src/ankiplusmcp/server.py`
- Test: `tests/mcp/library/test_figures.py`

**Interfaces:**
- Produces:
  - `Library.figures(book, section=None, offset=0, limit=20) -> dict(figures: list[dict(figure: str, label, caption, pdf_page, printed)], total, next_offset)` — captions in the section's page range (`figure` = `"<book>:<label>"`).
  - `Service.get_book_figure(workspace, figure: str, zoom=3) -> dict(artifact, caption, pdf_page, printed, images: int)` — renders the caption's page: the largest image placement on the page covering ≥ 5 % of it (as `export_figures` does), else the whole page; saves `media/book-<id>-<label>.png` inside the workspace (`store.edit`), so `get_image`, `ocr_image` and `build_occlusion` work on it. Same 20-million-pixel limit as `export_figures`.
  - Tools: `list_book_figures(book, section=None, offset, limit)` (read-only) and `get_book_figure(workspace, figure, zoom=3 (1–6))`.
- Deviation from spec §6.3 (builder's call, note in the PR): figure crops and OCR labels are made on demand when a figure is requested, not precomputed in tier 2, to keep the overnight parse and disk use small. `ocr_image` already reads labels from the returned artifact.

- [ ] **Step 1: Failing tests:** `test_figures_listed_by_section`, `test_get_book_figure_writes_workspace_artifact` (artifact PNG bytes start with `\x89PNG`, and `build_occlusion` accepts it), `test_unknown_figure_is_plain_error`.
- [ ] **Step 2–4:** Run FAIL → implement → PASS.
- [ ] **Step 5:** Commit `feat(library): list and export textbook figures into a workspace`.

---

### Task 9: Settings tool and setup reporting

**Files:**
- Modify: `src/ankiplusmcp/server.py`, `src/ankiplusmcp/library/library.py`, `src/ankiplusmcp/library/messages.py`
- Test: `tests/mcp/library/test_setup.py`

**Interfaces:**
- Produces:
  - Tool `save_library_settings(study_mode: Literal['slides','books','both']|None=None, conflict_rule: Literal['slides','book','ask']|None=None, current_subjects: list[str]|None=None, parser: Literal['local','llamaparse']|None=None) -> dict` → `Library.save_settings(**changes)` → `settings.save_library_settings`; when `study_mode` is first set and `conflict_rule` is unset, default it: `'slides'` for `slides`, `'book'` for `books`, nothing for `both` (the chat asks). Returns `status()`.
  - `status()['needs_you']` sentences (in order of importance): no books folder configured (`no_folder()`: tells a Claude Desktop user to open Settings → Extensions → AnkiPlus → Books folder; a Claude Code user to rerun their original `init` command with `--books <folder>` added, keeping their `--source-root` folders; pick by `ANKIPLUSMCP_INSTALL=='mcpb'`), unreachable folder, each `not_downloaded` book, `access_denied`, conflict rule missing for `both`.
  - `library_status`, `library_map`, `search_library`, `read_section` results include `setup_needed: true` + `guidance: 'Run the library setup in get_guidance topic "textbook-library" first.'` while settings are missing (they still work).
  - `status()['estimate']`: `"about N hours"` from `pages_unparsed × seconds_per_page` (`seconds_per_page` = measured average stored in `library.json['rates']` by Task 7's parser per origin, default 0.05 s text, 2.0 s OCR).

- [ ] **Step 1: Failing tests:** `test_save_settings_defaults_conflict_rule_by_mode`, `test_needs_you_lists_plain_fixes_without_codes` (assert no `E\d`, no `/library/`, no sha in any sentence), `test_no_folder_message_depends_on_install`, `test_tools_flag_setup_needed`.
- [ ] **Step 2–4:** Run FAIL → implement → PASS.
- [ ] **Step 5:** Commit `feat(library): settings tool and plain-language setup status`.

---

### Task 10: Overnight helper (macOS LaunchAgent) and the worker

**Files:**
- Create: `src/ankiplusmcp/library/helper.py`
- Modify: `src/ankiplusmcp/__main__.py` (`library-worker` command), `src/ankiplusmcp/server.py` (tool), `src/ankiplusmcp/library/library.py`
- Test: `tests/mcp/library/test_helper.py`

**Interfaces:**
- Produces in `helper.py`:
  - `LABEL = 'com.ankiplusmcp.library'`; `plist_path(home) = home/'Library/LaunchAgents'/f'{LABEL}.plist'`; launcher script at `<library_root>/helper/run.sh`; log at `<library_root>/helper/worker.log`.
  - `render_script(python: str, library_root: Path, plist: Path) -> str` — `/bin/sh` script: if `python` is not executable, or `"$python" -c 'import ankiplusmcp'` fails, run `launchctl bootout gui/$(id -u)/<LABEL>`, delete the plist and `exit 0` (self-removal); else `exec "$python" -m ankiplusmcp library-worker --library-root "<root>"`.
  - `render_plist(script: Path, log: Path) -> bytes` via `plistlib`: `Label`, `ProgramArguments=['/bin/sh', script]`, `StartInterval=1800`, `RunAtLoad=False`, `ProcessType='Background'`, `LowPriorityIO=True`, `Nice=10`, `StandardOutPath`/`StandardErrorPath=log`.
  - `install(library_root, home, python=sys.executable, platform=sys.platform, run=subprocess.run) -> dict(installed: bool, reason: str|None)` — non-darwin → `{'installed':False,'reason':'not_macos'}`; writes script + plist, `launchctl bootout` (ignore failure) then `launchctl bootstrap gui/<uid> <plist>`; a non-zero bootstrap → `{'installed':False,'reason':'launchctl'}`. Records `library.json['helper']={'installed':bool,'python':python}`.
  - `refresh_script(library_root, python)` — rewrite `run.sh` if the helper is installed (called at every server start so an updated `.mcpb` keeps working).
  - `remove(home, run)`.
  - `on_ac_power(run) -> bool` — `pmset -g ps` output contains `"AC Power"`; any error → False.
  - `quiet_hours(now: datetime) -> bool` — 22:00 ≤ local time or < 07:00.
  - `request_first_pass(library_root)` — touches `helper/run-now`; then `launchctl kickstart gui/<uid>/<LABEL>`.
  - `worker_main(argv, now=datetime.now, run=subprocess.run) -> int` — args `--library-root`, `--max-minutes` (default 480). Runs only if on AC power and (`quiet_hours` or `helper/run-now` exists; a run-now pass is capped at 3 minutes and deletes the file). Takes `FileLock(root/'.worker.lock', timeout=0)` (exit 0 if held). Starts `caffeinate -i -w <pid>` (darwin only). Loops `Library.parse_next` until empty, time cap, or `on_ac_power` turns False (checked between chapters). A `PermissionError` reading a book sets that book's `status='access_denied'` and continues. Writes one line per chapter to the log.
- Library fallback: `Library.start_background(cancel)` runs the same loop in a daemon thread inside the server when `library.json['helper']['installed']` is False and settings exist (low priority: one chapter, then `time.sleep(1)`), so non-mac or locked-down machines still finish while Claude is open.
- Tool `start_overnight_reading() -> dict(installed, message)`: `install(...)`; on success `request_first_pass` and message: `"I've set up overnight reading. If your Mac asks whether AnkiPlus can access files in Google Drive or a folder, click Allow. You may also see a notice that a background item was added; that's this."`; on failure message: `"I couldn't set up overnight reading on this Mac, so I'll read your books while Claude is open instead."` and start the fallback.

- [ ] **Step 1: Failing tests:** `test_install_is_noop_off_macos`, `test_install_writes_plist_and_bootstraps(tmp_path)` (fake `run` records `['launchctl','bootstrap',...]`; `plistlib.loads` of the file has `ProcessType=='Background'`), `test_script_self_removes_when_python_is_gone` (run the rendered script with `sh` and a fake `launchctl` on PATH that logs its args; python path `/nonexistent`; assert plist deleted and `bootout` logged), `test_worker_skips_on_battery`, `test_worker_runs_first_pass_outside_quiet_hours_and_clears_flag`, `test_worker_single_instance`, `test_worker_stops_when_power_is_unplugged_between_chapters`.
- [ ] **Step 2–4:** Run FAIL → implement → PASS.
- [ ] **Step 5:** Commit `feat(library): overnight LaunchAgent helper and resumable worker`.

---

### Task 11: Install paths: `.mcpb` Books folder field and `init --books`

**Files:**
- Modify: `mcpb/manifest.json`, `launcher/lib/init.mjs`, `launcher/test/init.test.mjs`
- Test: `tests/mcp/test_packaging_meta.py` (manifest), `launcher/test/init.test.mjs`

**Interfaces:**
- `manifest.json`: `user_config.books_folders = {type:'directory', title:'Books folder', description:'Optional. The folder with your textbook PDFs. AnkiPlus reads them to explain cards and never changes them.', multiple:true, required:false}`; append `"--books", "${user_config.books_folders}"` to `mcp_config.args` (the server's `nargs='*'` + empty-string dropping from Task 1 handles an unset field).
- `init.mjs`: `--books <folder>` (repeatable) validated like `--source-root`, emitted as `--books <abs>` in `serverFlags`. `uninstall` additionally runs `launchctl bootout gui/<uid>/com.ankiplusmcp.library` and removes `~/Library/LaunchAgents/com.ankiplusmcp.library.plist` when present (darwin only; shown in the dry-run list like other changes).
- [ ] **Step 1: Failing tests:** manifest test asserts the field exists, is optional and its arg follows `--books`; `init --books ~/Books` writes the absolute path of `~/Books` after `--books`; a non-folder `--books` errors like `--source-root`; `uninstall --dry-run` on darwin lists the LaunchAgent when the plist exists.
- [ ] **Step 2–4:** Run `.venv/bin/python -m pytest -q tests/mcp/test_packaging_meta.py` and `cd launcher && npm test` FAIL → implement → PASS.
- [ ] **Step 5:** Commit `feat(install): books folder in the Desktop extension and npx init`.

---

### Task 12: Companion guidance and student docs

**Files:**
- Create: `skills/ankiplusmcp/references/textbook-library.md`
- Modify: `skills/ankiplusmcp/SKILL.md` (one short section pointing to it), `src/ankiplusmcp/server.py` (`COMPANION_REFERENCES` + `GuidanceTopic` gain `'textbook-library'`), `docs/students.md` (new "Use your textbooks" section in §5), `CHANGELOG.md` (Unreleased line)
- Run: `python scripts/sync_companion.py`
- Test: `tests/mcp/test_companion.py` (topic served; existing sync check passes)

**Content of `textbook-library.md`** (general principles, reasoning left to Claude; match the existing references' voice):
- Setup chat: when `library_status` says setup is needed, ask the spec §6.2 questions one at a time in plain words; folder choice happens in the host's settings (say where); call `save_library_settings`; then `start_overnight_reading` while the student is there and tell them to click Allow. Only promise what `library_status` says is true.
- Reading the library: start from `library_map`/`search_library`; read only the sections a requirement needs with `read_section`; never page through whole chapters.
- Slides mode: slides decide every front; the book improves backs (mechanism, why) with `Book Ed p. <printed>` cites; on a disagreement follow `conflict_rule` (slides: front follows slides, back carries a cited flag; book: the reverse; ask: ask the student); list conflicts in the report; book figures may replace weak slide images.
- Book mode: resolve the named section via the map; that range is the ceiling; show a plan first (sub-headings, rough card count each, what is left out) and wait for "go"/"trim"; what is worth carding in a textbook (defined terms, clinical boxes, tables, labelled figures, main relationships); Extras follow `card-quality` (AnKing-style, short).
- Plain language: pass on `message`/`needs_you` sentences as they are; never show codes or paths.

- [ ] **Step 1: Failing test:** `get_guidance('textbook-library')` returns text containing `"conflict_rule"` and `"read_section"`.
- [ ] **Step 2–4:** Run FAIL → write the reference, update SKILL.md, sync, update server topic lists → PASS; `python scripts/check_versions.py` passes.
- [ ] **Step 5:** Commit `docs(skill): textbook library guidance for slides and book mode`.

---

### Task 13: Real-book verification on Hamza's Mac (read-only)

Not TDD; a verification pass through Remote Control on the Mac, after Tasks 1–12 are merged into the branch.

- [ ] **Step 1:** In a throwaway checkout, run a script that builds a `Library` with a temporary library root and `folders=[<the owner's Books folder on Google Drive>]`, calls `refresh(force=True)`, and prints per book: status, pages, headings count, detected-vs-bookmark split, page-map ranges, text quality, tier-1 seconds. Expected: Robbins and Gray's mapped; cloud-only books listed as not downloaded; scan returns even if Drive is unresponsive.
- [ ] **Step 2:** Check Gray's: `search('pharynx')` reaches the pharynx section; its printed pages ≈ 1040–1052 (offset 28); `read_section` text has repaired words (no "TEM PORAL"); vagus supply sentence from p. 1051 is findable with `search('vagus pharyngeal')`.
- [ ] **Step 3:** Time `parse_chapter` on one Gray's chapter and one Robbins chapter; record seconds per 100 pages per origin in the PR and set the defaults in Task 9's estimate to the measured values.
- [ ] **Step 4:** Do not install the LaunchAgent on Hamza's Mac in this pass (that is the student-facing setup; he can try it from the PR). Delete the temporary library root. No Anki writes.
- [ ] **Step 5:** Commit any tuned defaults/heuristics with the measurements in the commit message, then push and update the PR description with results.
