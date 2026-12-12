# Changelog

Releases are published on the
[releases page](https://github.com/Hamza-Xoho/ankiplusMCP/releases) with the
Claude Desktop extension and the skill zip attached.

## 0.3.15 (2026-12-12)

- **AnkiPlus Cloze note type.** `get_note_type_kit` serves a cloze note type
  in the AnKing Step look (Arial, blue answers, centred italic backs,
  phone-sized figures, a small source footer). On a first build Claude creates
  it with the Anki MCP when the student has no cloze type of their own, and
  never restyles an existing one without asking.
- **Back images.** `prepare_media` crops, sizes and names a slide or book
  figure for a card's back; `export_figures` with `native: true` saves a
  slide's embedded figure at its own resolution.
- **Refactor ledger.** `save_snapshot` keeps notes' "before" from the Anki MCP,
  and `compare_readback` checks the readback for changed answers, lost clozes,
  reset history, missing tags and missing images.
- **AnKing-look warnings.** `check_cards` with `look: true`.

Merged:

- AnkiPlus Cloze kit, back images, native figures, refactor ledger (#21)

## 0.3.14 (2026-12-12)

- **Cards in the AnKing look.** The companion skill now spells out the AnKing
  Step style: short fronts with a bold subject, backs of one to three lines or
  just a figure, and the source in a small footer. Every build looks for a slide
  or textbook figure for the back, and anatomy occlusions use the textbook
  figures the slides show.
- **Slides set the ceiling.** In a lecture build the slides limit what a card
  may ask; textbooks fill thin topics and supply backs and figures on every
  build where Books are set up.
- **Refactor an existing deck.** New `refactoring-a-deck` guidance: a pilot
  lecture, then batches; cloze numbers and answers kept; studied cards whose
  question would change go to the student first; retired cards suspended and
  tagged, never deleted; snapshot before and readback after.

Merged:

- Skill: AnKing look, slides as ceiling, refactor workflow (#20)

## 0.3.13 (2026-11-29)

Merged:

- save_cards: accept expected_revision "latest" (#18)
- Skill: keep context cost down when inspecting cards and closing a build (#19)

## 0.3.12 (2026-11-29)

Merged:

- list_figures: compact listing by default (#17)

## 0.3.11 (2026-11-29)

- **One install for Claude Code.** AnkiPlus is now a Claude plugin:
  `claude plugin install ankiplusmcp --marketplace Hamza-Xoho/ankiplusMCP`
  brings the server and the companion skill together, asks for your lecture
  and Books folders, and updates from the marketplace. Only uv is needed, no
  Node.
- **Claude Desktop: the skill from the marketplace.** Instead of uploading the
  skill zip, add the `Hamza-Xoho/ankiplusMCP` marketplace under Customize →
  Plugins and install **AnkiPlus skill**; it keeps itself up to date and also
  reaches Cowork and Claude Code. The server is still the `.mcpb` extension,
  because chat can't run a plugin's local server.

Merged:

- Install AnkiPlus as one Claude plugin (server + skill) (#16)

## 0.3.10 (2026-11-29)

- Companion skill: card backs (Extras) are written to be read at a glance, in
  the shape AnKing uses: one to three short bullets (why, a case or clinical
  consequence, the confusable contrast) plus a figure, with the source as a
  quiet footer. Textbooks supply context and figures rather than being
  summarised onto the card, and source disagreements stay in the report.

Merged:

- Skill: write card backs to be read at a glance (#13)

## 0.3.9 (2026-11-29)

- **Textbook library.** Choose a Books folder and AnkiPlus maps your textbook
  PDFs right away, reads them fully overnight on a charging Mac, and lets Claude
  search them, read a section and use their figures. Cards built from slides
  get better backs with book page citations, or a book section can be the
  source itself, with a plan shown first. See
  [Use your textbooks](docs/students.md#use-your-textbooks).
  Books in Google Drive, iCloud or another sync folder are copied into
  AnkiPlus's data folder once they have downloaded, and read from there.

Merged:

- Textbook library: book map, search, section reads and overnight parsing (#15)

## 0.3.8 (2026-11-29)

- Rerunning `init` upgrades a companion skill that any earlier release
  installed, without `--force`, even when the install record has no
  fingerprint for it (installs from 0.3.2 and earlier hit this). Only a copy
  you changed yourself is refused. Each release now records its skill's
  fingerprint in `launcher/lib/released-skills.json`.
- A replaced skill copy is backed up in AnkiPlus's data folder
  (`skill-backups/`) instead of beside the skill, where Claude showed it as a
  second skill.

Merged:

- Upgrade a released skill copy without --force (#12)

## 0.3.7 (2026-11-29)

- When the companion skill looks for existing cards for a lecture, it still
  unsuspends the cards that test what the lecture taught, and now also lists
  related suspended cards from the same searches (for example a risk factor the
  slides left out) as a numbered list. Reply with the numbers you want and only
  those are unsuspended. Keyword hits outside the lecture's scope are left out.

Merged:

- Skill: suggest related AnKing cards for you to pick (#11)

## 0.3.6 (2026-11-29)

- **Finished extractions list image-occlusion candidates.** The `extract_source`
  job result now carries a `figures` summary: counts, and the labelled diagrams
  ranked by clean OCR labels, with logos, title banners, text slides and
  repeated figures left out. The full list is `source/occlusion_candidates.json`,
  and each figure in `list_figures` has a `quality` record.
- OCR no longer merges a column of separate labels ("Sphenoid bone",
  "Nasopharyngeal tonsil", ...) into one region, so one mask no longer hides a
  whole column. Multi-line labels still merge.
- OCR drops case-scrambled misreads of stylised text ("TIee pOSteTTOT VIewS")
  and copyright lines. Existing extractions are redone once (cache version 6).
- `build_occlusion` returns every field of the stock Image Occlusion note type
  (empty Header, Back Extra and Comments), which the Anki MCP requires.
- Companion skill: courses that already use image occlusion get it for labelled
  diagrams by default; a skipped diagram gets a reason in the report.

Merged:

- Rank image-occlusion candidates and clean up OCR figure labels (#10)

## 0.3.5 (2026-11-29)

- Claude is pointed at the companion guidance even in setups that drop MCP
  server instructions (for example a cloud session using a linked computer):
  `capabilities`, `create_workspace`, `get_workspace` and `list_workspaces`
  now return a one-line `guidance` hint, and their descriptions say the same.

Merged:

- Carry the companion-guidance pointer in tool results (#9)

## 0.3.4 (2026-11-29)

- `check_cards` warns about cloze answers that a card gives away (`LEAK`, for
  example a visible "thyropharyngeus" next to a hidden "thyroid") and clozes
  that cram in a list of three or more items (`LIST`).
- The companion skill suggests `save_cards` plus `check_cards` on larger builds,
  and covers lecture-vs-AnKing conflicts, paging searches that hit their limit,
  searching every shared deck, and avoiding near-duplicate activation.

Merged:

- check_cards: warn on leaking sibling clozes and list clozes (#8)

## 0.3.3 (2026-11-29)

- The companion skill gives each lecture its own deck when the usual deck path
  can't be created, and tells you where to drag it, instead of mixing lectures
  in one deck. It also asks for fewer, fuller steps (fewer repeat fetches, no
  fallbacks before the main path fails, figures followed to the end) and keeps
  a coverage record with the build report.

Merged:

- Skill: lecture deck placement, run efficiency and coverage record (#7)

## 0.3.2 (2026-11-29)

- **Updates are automatic.** Installs made with `init` check for a new
  release about twice a day, install it in the background and switch to it
  when Claude restarts. `init --pin` keeps a fixed version. Claude Desktop
  extension users are told when a new `.mcpb` is out. `ANKIPLUSMCP_UPDATES=off`
  turns checks off.
- The install command now follows the latest release
  (`npx -y github:Hamza-Xoho/ankiplusMCP#semver:x init ...`).
- Releases are published automatically when a change merges to `main`.
- Rerunning `init` removes old private copies of the server, keeping the newest two.
- `init` refuses a `--source-root` that is not an existing folder, and says
  so when the path still contains quote marks (for example from quoting it
  twice), instead of registering a path the server cannot read.

Merged:

- fix(launcher): refuse a --source-root that is not a folder (#3)
- Make OCRia-nano-1 the default OCR engine (Tesseract as fallback) (#4)
- feat: release on merge and keep installs up to date (#5)

## 0.3.1 (2026-11-29)

Easier, sturdier installs for students.

- **Claude Desktop extension.** Each release attaches `ankiplusmcp-<version>.mcpb`:
  drag it into Settings → Extensions, pick your lecture folders, done. No
  Node, uv or terminal needed. Previews are included by default.
- **`init` installs a private copy of the server** and registers it by
  absolute path. Hosts start it without Node, without a PATH lookup and
  without network, so Claude Desktop finds it and it works offline. Previously
  every start fetched the release from GitHub, and Claude Desktop entries used
  a bare `npx` that GUI apps often cannot find.
- **Rerunning `init` upgrades** entries and skill copies an earlier `init`
  wrote, without `--force`. `uninstall` also removes the private copy (your
  workspaces stay).
- **The companion skill now ships inside the server** as `get_guidance`
  topic `companion` (plus its reference topics), and the server's instructions
  point hosts without the skill to it. `ankiplusmcp-skill.zip` is attached to
  each release for upload in Claude's settings.
- **Homebrew Tesseract is found under Claude Desktop**, which starts servers
  with a short PATH.
- `--source-root` accepts several folders after one flag.
- Claude Desktop's config path on Windows (`%APPDATA%\Claude`) and a Windows
  data folder; Windows remains untested.
- New [student guide](docs/students.md) and [Connect Claude to Anki](docs/connect-anki.md).
- Includes the changes merged after 0.3.0: the Playwright bootstrap fix for
  `setup`, and the rewritten companion skill (reuse-first card building,
  reviewing existing cards, applying reviewed edit batches).
- CI: a flaky preview test now allows for a slow first Chrome start; a new
  job validates and starts the Desktop extension; a release workflow publishes
  tagged releases.

## 0.3.0 (2026-11-11)

Speed and core work: lecture text readable while figure labels are still being
read, an OCR cache, the system Chrome for previews, typed render rows.

## 0.2.0 (2026-11-10)

The npm launcher (`init`, `doctor`, `setup`, `uninstall`) and the
independent MCP tools.
