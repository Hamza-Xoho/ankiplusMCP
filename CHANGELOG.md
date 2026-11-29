# Changelog

Releases are published on the
[releases page](https://github.com/Hamza-Xoho/ankiplusMCP/releases) with the
Claude Desktop extension and the skill zip attached.

## Unreleased

- When the companion skill looks for existing cards for a lecture, it still
  unsuspends the cards that test what the lecture taught, and now also lists
  related suspended cards from the same searches (for example a risk factor the
  slides left out) as a numbered list. Reply with the numbers you want and only
  those are unsuspended. Keyword hits outside the lecture's scope are left out.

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
