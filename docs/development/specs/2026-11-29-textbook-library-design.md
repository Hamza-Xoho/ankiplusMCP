# Textbook library: design

Date: 2026-11-29 · Status: draft for Hamza's approval · Platform: macOS only (for now)

## 1. Intent

Lecture slides are often presenter notes: they list what to know but rarely explain it, and they
sometimes get things wrong. Students already own the textbooks that explain the material. AnkiPlus
should let Claude use a student's own textbook PDFs while making cards, without reading whole books
each time.

The library supports two kinds of student:

- **Slides students (Hamza).** Exams follow the lecture slides. The slides decide what gets carded.
  The books make the backs better (the mechanism, the "why") and flag where the slides look wrong.
- **Textbook students (Emaan, Hamza's cousin).** She has no slides and studies straight from the
  textbooks. She asks for things like "card the pharynx section from Gray's". The named book section
  is both the source and the limit of what gets carded.

### Evidence so far (L010 pharynx A/B, 2026-11-29)

`/mnt/project-files/anki-L010-textbook-ab-2026-11-29/results.md` (project files). Same slides, one arm
with Gray's for Students 3e:

- Gray's changed **0 of 31 fronts** and **29 of 31 backs**: mechanisms plus page citations.
- It surfaced 3 slide errors or omissions that the slides-only arm missed, and gave page citations
  for 2 more. Example: the slides give the cranial accessory nerve as the motor supply of the
  pharyngeal muscles; Gray's (p. 1051) gives the vagus.
- Only ~400 of the chapter's 10,500 parsed lines were needed, and the chapter's headings were enough
  to find them. That is the basis for the "map" design.
- Parse quirks: printed page numbers appear as bare lines after each page's content. Printed and PDF
  page numbers differ (Gray's: PDF = printed + 28). Figure labels in OCR text are garbled.

## 2. Who it is for, and what success looks like

The primary user is **non-technical** (Emaan). Hamza is technically inclined, but most students are
not, so his setup is the power-user path, not the design target.

Success means:
- Emaan installs one thing (the Claude Desktop package), points it at her books folder in a chat, and
  from then on can say "card the pharynx section from Gray's" and get a sensible, sized plan, then
  cards with cited backs.
- Hamza's lecture builds get textbook-backed backs and cited slide/book conflict flags, with the
  slides still deciding what gets carded.
- A lecture or section build reads only the map plus the sections it needs: about the same token
  cost as a lecture build today (10–25k tokens of book text for a pharynx-sized section).

## 3. Goals, non-goals, anti-goals

**Goals**
- A library of the user's own textbook PDFs, configured once, kept current when books are added or
  changed.
- A compact **map** (book → chapter → section headings, with PDF and printed page numbers, plus a
  figure caption list) that is all Claude reads by default. Section text and figures are fetched on
  demand.
- Two source modes for card building: slides mode and book mode (§7).
- A one-time setup chat, with no terminal step and no config-file editing.
- An overnight full parse that survives sleep, shutdown and Claude being closed.

**Non-goals (for now)**
- Windows or Linux support for the library (the existing server stays cross-platform; the library
  and helper are macOS-first).
- Embeddings and semantic search. Keyword search over the map and section text comes first.
  Embeddings are a later option if keyword search proves to miss things.
- Cloud parsing as the default. LlamaParse stays an optional, hidden extra for people who have a key.
- Changing Emaan's current separate project. Hamza will update that himself; do not touch it.
- Books outside PDF (EPUB and the like).

**Anti-goals: these would be failures even if it technically works**
- Any step that needs a terminal, a config file, an API key or an account for a basic student.
- Claude reading or pasting whole books or whole chapters into context.
- Uploading the user's copyrighted textbooks anywhere. Everything stays on the device.
- Books changing *what* gets carded in slides mode (the fronts), or silently overriding the slides
  on a conflict.
- In book mode, carding everything in a section with no plan the student can trim first.
- Error messages in developer language ("E24", stack traces, file hashes).

## 4. Constraints

- **Install paths:** Claude Desktop `.mcpb` package (primary; `mcpb/manifest.json` already has a
  `directory` user_config for lecture folders) and Claude Code `npx … init` (power users).
- **The MCP server only runs while Claude is open.** An overnight parse therefore needs a separate
  background process (§6).
- **Google Drive cloud-only files.** Hamza's books live in Google Drive for desktop. Several are
  placeholders that aren't downloaded, and the Drive app sometimes doesn't respond. Reading one hangs
  or fails. The library has to detect this and say so plainly.
- **Existing extraction limits.** `extract_source` refuses PDFs over 500 pages and searches by
  substring. Books run 500–3,300 pages, so the library needs its own chunked path. It can reuse the
  page/figure extraction and OCRia per chapter.
- **Book quality varies.** Robbins 11e is born-digital with 3,124 bookmarks. Gray's for Students 3e
  is a scan with a ClearScan text layer (letter-spaced: "TEM PORAL A N D") and only 15 bookmarks.
  Netter is a 3,338-page atlas whose value is its figures.
- **Library size (Hamza's):** 11 PDFs, 1.2 GB, about 13,000 pages.
- Source-root rules stay: the server reads only folders the user chose. The books folder becomes one
  of them.

## 5. Approaches considered

| | Approach | Trade-off | Verdict |
|---|---|---|---|
| **A** | **Library inside ankiplusMCP**, plus a small macOS background helper for the overnight parse | One install, free, offline; reuses extraction, OCRia and jobs. Costs: the server grows, and an installer-managed background helper is needed. | **Chosen by Hamza** |
| B | Separate "library" app or MCP server that any tool can use | Cleaner separation, reusable by other projects; but two installs and two update paths for a non-technical student | Rejected |
| C | Cloud index (LlamaCloud or similar) | No local compute or overnight run; but needs an account and key, costs per page, and uploads copyrighted books to a third party | Rejected as default; LlamaParse kept as an optional parser |

## 6. The library

### 6.1 Settings

One settings file next to the existing `config.toml` (`platformdirs` config dir), extended with new
keys. The user never edits it. The setup chat writes it through a tool.

| Key | Meaning |
|---|---|
| `books_folders` | Folders holding textbooks (also added to the source roots) |
| `study_mode` | `slides`, `books`, or `both` |
| `conflict_rule` | When slides and a book disagree: `slides` (default for slides users), `book`, or `ask` |
| `current_subjects` | Optional; orders the overnight parse (e.g. MED231 → anatomy, histology, embryology first) |
| `parser` | `local` (default) or `llamaparse` (hidden; needs a key) |
| deck/tag conventions | Existing `profile` / `note_type` / `tag_root`, or "copy what my Anki already does" |

### 6.2 Setup: a one-time chat

On first use, the server reports "no library settings" in its capabilities and tool results, and
the companion skill has Claude run setup as a short, plain conversation:

1. What do you study from? (slides / textbooks / both)
2. Where are your textbooks? (folder, or none). The folder itself is chosen only by the user, never
   by a tool: Claude Desktop users pick it in a new optional **Books folder** field in the package's
   settings form (a `directory` user_config beside `lecture_folders`), and the chat tells them where
   that is and confirms what it finds. Claude Code users pass `init --books <folder>`. *(My call: a
   tool that could add readable folders at runtime would let any text Claude reads steer it to read
   `~`; keeping the choice in the host's form keeps the "reads only folders the user chose" rule.)*
   → "Found 11 books, about 13,000 pages. They're ready to search now. I'll read them properly
   tonight while your laptop is charging. OK?"
3. Only if `both`: when slides and a book disagree, which does your exam follow?
4. Deck and tag naming, or copy the existing collection's conventions.

"Change my settings" or "I got a new textbook" reruns only the relevant part. The LlamaParse question
is not asked. A user with a key can say so and the setting is stored.

### 6.3 Indexing in two tiers

**Tier 1: quick map, every book, right away (seconds per book, free).**
- Discover PDFs in the books folders. Record per book: content hash, size, mtime, page count, title
  (from the filename, which already carries title, edition and authors), subject (from the folder
  name).
- Build the heading tree from PDF bookmarks. Where bookmarks are sparse (fewer than ~1 per 20
  pages, like Gray's with 15), add headings detected from the text layer (font size and weight).
- Detect printed page numbers per page from the text layer (header/footer digits), and store the
  PDF ↔ printed mapping as ranges with offsets.
- List figure captions ("Fig. 8.204 …") with page numbers where the text layer has them.
- Pages with no usable text layer are marked "needs parse". The map still shows their headings from
  bookmarks.
- Cheap text-layer cleanup (rejoining letter-spaced words such as "TEM PORAL" → "TEMPORAL") runs in
  tier 1 when it is fast enough, so a scanned book's text is searchable before the overnight parse.
  Setup only promises what is true: "searchable now" when the text layer is good, "headings now, full
  text tonight" when it isn't. Book mode never waits for the night, because a needed chapter is
  parsed on demand. *(My call.)*

**Tier 2: full parse per chapter (overnight by default, on demand as a backup).**
- Parse a chapter at a time (bookmark level 1, or ~50-page chunks when there are no bookmarks):
  clean section text in reading order, a better heading tree, figure crops with OCRia labels, and
  repaired spacing for ClearScan-style text.
- Text-layer pages use the text layer. OCRia is used only for pages without text, or whose text fails
  a quality check (for example letter-spacing artifacts). The builder picks the exact check and
  documents it.
- Each finished chapter is saved immediately (checkpoint), so any interruption resumes at the next
  unparsed chapter.
- Queue order: chapters that a lecture or request is waiting on, then subjects in
  `current_subjects`, then everything else, with the largest, least-used books last.
- **On demand:** if a build needs a chapter that isn't parsed, that chapter jumps the queue and is
  parsed during the build (minutes, not hours). Until then the build can use tier-1 text.

### 6.4 The overnight helper (macOS)

- A small per-user `launchd` LaunchAgent, installed and removed by the server/installer without the
  user doing anything. It runs the parse queue with the same code as the server, outside Claude.
- It runs only on AC power. It uses `caffeinate` (or the equivalent power assertion) to keep the
  machine awake only while plugged in and working. It pauses on battery and resumes on power.
- It shares the library's on-disk state with the server through file locks, like the existing
  `Jobs` owner leases, so the server and the helper never parse the same chapter at once.
- **macOS privacy prompts.** A background process reading Google Drive (`~/Library/CloudStorage`) or
  protected folders triggers a one-time macOS access prompt, and at night nobody is there to click
  it. So setup runs the helper's first pass **while the user is present** and Claude tells them to
  click Allow. If access is later denied, the helper records that, and the next chat tells the
  student the one fix in plain words.
- The helper parses only books already on the Mac. It never triggers a Drive download of a
  cloud-only book; those are reported as "not downloaded" (§6.6).
- **Lifecycle** *(my call)*: the helper runs a stable copy of its launcher kept in the data dir, not
  inside the versioned `.mcpb` bundle path. On each run it checks that AnkiPlus is still installed and
  removes its own LaunchAgent if not, because `.mcpb` has no uninstall hook. macOS's "Background
  Items Added" notice is expected, and setup mentions it in one line. No code signing for now.
- If the helper can't be installed (restricted machine), parsing falls back to running while Claude
  is open, and setup says so plainly.

### 6.5 Storage

Under the existing data dir (`platformdirs.user_data_path('ankiplusmcp')/library/`):
- `library.json`: books, hashes, status per chapter (`mapped` / `parsed` / `failed: reason`).
- `<book-hash>/map.json`: heading tree, page mapping, figure captions.
- `<book-hash>/chapters/<n>/`: section text, figures, OCR labels.
- A full-text index (SQLite FTS5 is the natural choice; the builder decides) over headings and parsed
  section text.

Keying by content hash means a renamed or moved file keeps its index, and an edited file is
re-indexed.

### 6.6 Keeping it current

Every server start, and every library tool call (cheaply, by mtime/size first, then hash on
change), rescans the books folders:
- New file → tier-1 map now, chapters queued for tier 2.
- Changed hash → old index dropped, re-mapped, re-queued.
- Same hash at a new path → path updated, nothing re-parsed.
- Missing file → marked missing, not deleted (the folder may be temporarily offline).
- Cloud-only placeholder → marked "not downloaded", with the plain fix (§8).

## 7. Retrieval: what Claude sees

New AnkiPlus tools (names are the builder's call):

| Tool | Returns |
|---|---|
| `library_status` | Settings summary, books with mapped/parsed progress, and anything needing the user (in plain words) |
| `library_map` | The heading tree for one book or a subtree (headings, PDF + printed pages, parse state), paginated. This is the default view. |
| `search_library` | Keyword hits across headings, captions and parsed text: book, section path, printed page, short snippet |
| `read_section` | Text of one section or page range, paginated like `read_source`, with printed page markers. Triggers an on-demand parse when needed. |
| `list_book_figures` / `get_book_figure` | Figures in a section with captions and OCR labels; the image as an artifact that occlusion and cards can use |
| `save_library_settings` | Used by the setup chat |

Claude never receives a whole chapter by default. Responses are bounded the way `read_source` is
today.

## 8. Card building with the library

Both modes run through the AnkiPlus MCP tools and the companion skill (`skills/ankiplusmcp/`), which
is how lecture builds are done now. The legacy `cards` CLI and `/anki2` pipeline (frozen per
`AGENTS.md`) are out of scope and unchanged.

**Slides mode (the lecture is the source).**
- Unchanged: extract the slides, list requirements, match existing cards, author the gaps. The slides
  decide every front.
- New: for each requirement, Claude may search the map and read the matching section to write the
  back (mechanism, context, "why"), citing `Book Ed p. <printed>`.
- Conflicts follow `conflict_rule`. With `slides` (Hamza): the front follows the slides; the back
  carries a cited flag, for example "Gray's 3e p. 1051 gives the vagus; the slides give the cranial
  accessory. Check what your exam expects." The report lists all conflicts.
- Book figures may replace weak slide images, for example ones marked "verify original source", when
  they show the same thing.

**Book mode (a book section is the source).**
- The request names a book and a section ("the pharynx section from Gray's"). Claude resolves it
  through the map to a heading range, and that range is the ceiling.
- **Plan before writing:** Claude shows the sub-headings, a rough card count per sub-heading, and
  what it would leave out as detail. The student says "go" or "trim". The plan uses headings only, so
  it is cheap.
- What counts as worth carding in a textbook: bold or defined terms, clinical boxes, tables, labelled
  figures (image occlusion), and the main relationships (supply, drainage, relations). Comprehensive
  detail is skipped unless asked for.
- Other books may still enrich backs (for example a Netter plate). `conflict_rule` defaults to `book`.

The companion skill (`skills/ankiplusmcp/`) gets this as guidance in its existing style: general
principles, with the reasoning left to Claude.

## 9. Plain-language behaviour

Everything the student sees is a sentence with at most one action, for example:
- "Your 11 books are ready to search. I'll read them properly tonight while your laptop is charging."
- "Google Drive hasn't downloaded *Gray's Anatomy for Students* onto this Mac yet. In Finder,
  right-click the Books folder and choose **Make available offline**, then ask me again."
- "Last night I read 6 of your 11 books. Physiology is next."

Error codes and internals stay in logs and `get_job` details, not in what Claude tells the student.

## 10. Decided vs left to the builder

**Decided with Hamza**
- Approach A (inside ankiplusMCP). macOS only for now.
- Slides set the ceiling in slides mode; books improve backs, never fronts.
- Book mode exists for textbook-only students; the named section is the ceiling; there is a plan
  step before writing.
- Conflict rule is a per-user setting (Hamza: slides win, with a cited flag on the back).
- Full parse is a one-time overnight run by default, resumable, plugged in only, with an on-demand
  chapter fallback.
- Setup is a one-time chat; the design target is a non-technical user.
- Local parsing by default; LlamaParse optional.
- Two setup steps happen outside the chat, with Claude guiding: picking the books folder in Claude
  Desktop's AnkiPlus settings, and clicking Allow once on the macOS access prompt (plus seeing the
  "Background item added" notice).

**My calls (Hamza can override)**
- Two-tier indexing, with the quick map available immediately.
- Keyword/FTS search first; embeddings deferred.
- Content-hash keyed storage; missing files marked, not deleted.
- LaunchAgent helper for the overnight run, run once during setup so the macOS access prompt
  appears while the student is there; stable copy in the data dir; self-removes if AnkiPlus is
  uninstalled; never triggers Drive downloads.
- Tier-1 letter-spacing repair, so scanned books are searchable before the overnight parse.
- Legacy `cards` CLI and `/anki2` out of scope.
- Book-mode `conflict_rule` default = `book`.

**Left to the builder**
- Exact tool names, schemas and pagination limits.
- Heading detection heuristics, the text-quality check, the ClearScan spacing repair.
- The FTS engine and index schema.
- Chapter chunking when there are no bookmarks.
- How the helper is installed and removed from the `.mcpb` and the `npx init` paths.
- Measuring real parse time per 100 pages (text layer vs OCRia), and showing estimates in setup.
- Build order. A sensible slice: tier-1 map + `library_map`/`read_section`/`search_library` (enough
  for both modes on text-layer books) → settings + setup chat → tier-2 parse + helper → figures →
  skill guidance.
