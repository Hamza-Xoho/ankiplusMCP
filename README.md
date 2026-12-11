<a id="readme-top"></a>

<!-- PROJECT SHIELDS -->
<div align="center">

[![Latest release][release-shield]][release-url]
[![CI][ci-shield]][ci-url]
[![MIT License][license-shield]][license-url]
[![Python 3.12+][python-shield]][python-url]
[![Model Context Protocol][mcp-shield]][mcp-url]
[![Works with Claude][claude-shield]][claude-url]

</div>

<!-- PROJECT LOGO -->
<br />
<div align="center">
  <a href="https://github.com/Hamza-Xoho/ankiplusMCP">
    <img src="mcpb/icon.png" alt="AnkiPlus logo" width="96" height="96">
  </a>

  <h1 align="center">AnkiPlus MCP</h1>

  <p align="center">
    <strong>Turn your lecture slides into Anki cards you can see, check and approve, right inside Claude.</strong>
    <br />
    Built by a medical student, for students who would rather study the cards than spend the evening making them.
    <br />
    <br />
    <a href="docs/students.md"><strong>Read the student guide »</strong></a>
    <br />
    <br />
    <a href="https://github.com/Hamza-Xoho/ankiplusMCP/releases/latest">Download for Claude Desktop</a>
    &middot;
    <a href="docs/connect-anki.md">Connect Anki</a>
    &middot;
    <a href="https://github.com/Hamza-Xoho/ankiplusMCP/issues/new/choose">Report a problem</a>
    &middot;
    <a href="https://github.com/Hamza-Xoho/ankiplusMCP/issues/new">Suggest a feature</a>
  </p>
</div>

<!-- TABLE OF CONTENTS -->
<details>
  <summary>Table of contents</summary>
  <ol>
    <li>
      <a href="#about-the-project">About the project</a>
      <ul>
        <li><a href="#what-it-does">What it does</a></li>
        <li><a href="#how-it-fits-together">How it fits together</a></li>
        <li><a href="#built-with">Built with</a></li>
      </ul>
    </li>
    <li>
      <a href="#getting-started">Getting started</a>
      <ul>
        <li><a href="#prerequisites">Prerequisites</a></li>
        <li><a href="#install-in-claude-desktop-no-terminal">Install in Claude Desktop</a></li>
        <li><a href="#install-in-claude-code">Install in Claude Code</a></li>
        <li><a href="#connect-anki">Connect Anki</a></li>
        <li><a href="#staying-up-to-date">Staying up to date</a></li>
      </ul>
    </li>
    <li><a href="#usage">Usage</a></li>
    <li><a href="#tools">Tools</a></li>
    <li><a href="#documentation">Documentation</a></li>
    <li><a href="#roadmap">Roadmap</a></li>
    <li><a href="#contributing">Contributing</a></li>
    <li><a href="#license">License</a></li>
    <li><a href="#contact">Contact</a></li>
    <li><a href="#acknowledgments">Acknowledgments</a></li>
  </ol>
</details>

<!-- ABOUT THE PROJECT -->
## About the project

<!-- SCREENSHOT PLACEHOLDER: replace docs/images/demo.png with a real screenshot or short GIF of Claude drafting cards from a lecture. -->
[![AnkiPlus in Claude Desktop][product-screenshot]](docs/images/demo.png)

You've just sat through a two-hour lecture with 80 slides. Making good cards
from it takes another evening: finding what your existing deck already covers,
writing clozes for the gaps, cropping diagrams, hiding labels for image
occlusion, then fixing the cards that came out wrong.

AnkiPlus hands the mechanical part of that to Claude. Point Claude at a lecture
PDF and ask for cards in plain English. AnkiPlus gives Claude the tools to
**read the slides, pull out the diagrams, read their labels, build image
occlusions, check formatting and show you exactly how each card will look**.
Claude writes the questions; you look at the previews and decide what goes
into Anki.

Why students use it:

* **Nothing reaches Anki without your OK.** You see front and back previews of
  every card first, and Claude asks before it changes your collection.
* **Reuse before you write.** Claude can check which of your existing cards
  (AnKing or your own) already cover the lecture, and only draft the gaps.
* **Diagrams become image-occlusion cards.** Labels are read automatically with
  a built-in OCR model; nothing else to install.
* **Your files stay yours.** AnkiPlus runs on your computer, reads only the
  lecture folders you choose, and never edits the originals.
* **One install, automatic updates.** A Claude plugin that brings the server
  and its card-writing skill together in Claude Code, or a Claude Desktop
  extension plus the skill from the same plugin marketplace.

> [!NOTE]
> AnkiPlus is an MCP server: a set of tools that Claude uses. It has no window
> or chat of its own. You talk to Claude as usual, and Claude decides when to
> use AnkiPlus.

<p align="right">(<a href="#readme-top">back to top</a>)</p>

### What it does

| Your study task | What AnkiPlus gives Claude |
| --- | --- |
| Make cards from a lecture | The slide text, slide numbers, figures and learning objectives to draft from. |
| Reuse cards you already have | Lecture material and previews so Claude can compare your existing Anki cards with the lecture, then draft only the gaps. |
| Learn a labelled diagram | Label positions read by OCR, and image-occlusion masks that hide them for recall. |
| See how cards will look | Front/back images, and contact sheets with many card previews on one image. |
| Improve an existing deck | Local copies, formatting checks, suggested edits and a before/after preview. |
| Know what you've missed | Optional checks against the slides and objectives, with a note of anything left out on purpose. |
| Get cards into Anki | Checked add/update requests and media, ready for the Anki connector to apply. |

A **cloze** hides part of a sentence: "The {{c1::sinoatrial node}} sets the
heart rate." An **image occlusion** hides part of a diagram. A **workspace** is
a local folder that holds one task's lecture copy, cards, previews and results,
so Claude can pick up where you left off.

<div align="center">
  <!-- SCREENSHOT PLACEHOLDER: replace these with a real render_cards contact sheet and a real image-occlusion mask preview. -->
  <img src="docs/images/preview-contact-sheet.png" alt="Card preview contact sheet" width="48%">
  &nbsp;
  <img src="docs/images/occlusion-preview.png" alt="Image occlusion mask preview" width="48%">
</div>

### How it fits together

```mermaid
flowchart LR
    You([You]) -- "study task in plain English" --> Claude
    Claude -- "read slides, OCR, previews, checks" --> AnkiPlus[AnkiPlus MCP<br/>on your computer]
    AnkiPlus -- "your lecture folders (read-only)" --> PDFs[(Lecture PDFs)]
    Claude -- "approved adds and edits" --> AnkiMCP[Anki connector<br/>e.g. AnkiMCP]
    AnkiMCP --> Anki[(Your Anki<br/>collection)]
```

| Part | Its job |
| --- | --- |
| **You** | Choose what to learn, look at the cards, approve changes. |
| **Claude** | Understand the lecture, write the questions, choose which tools to use. |
| **AnkiPlus** | The mechanical work: reading PDFs, OCR, masks, checks, previews, preparing changes. |
| **An Anki connector** | Search your collection and apply the changes you approved. |

AnkiPlus never connects to Anki itself, so it can't change your collection by
accident. Claude reaches Anki through a separate connector such as
[AnkiMCP][ankimcp-url]; see [Connect Anki](#connect-anki).

<p align="right">(<a href="#readme-top">back to top</a>)</p>

### Built with

* [![Python][python-badge]][python-url]
* [![MCP Python SDK][mcp-sdk-badge]][mcp-sdk-url]
* [![PyMuPDF][pymupdf-badge]][pymupdf-url] for lecture PDFs
* [![OCRia-nano-1][ocria-badge]][ocria-url] (via liteparse) for diagram labels
* [![Playwright][playwright-badge]][playwright-url] for card previews
* [![Pillow][pillow-badge]][pillow-url] for images and masks
* [![Node.js][node-badge]][node-url] for the dependency-free installer
* [![uv][uv-badge]][uv-url] for the private Python environment

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<!-- GETTING STARTED -->
<a id="quick-start"></a>
## Getting started

> [!TIP]
> **New to this? Follow the [student guide](docs/students.md).** It takes
> about 15 minutes, most of it waiting for a download, and needs no coding.

### Prerequisites

* A Mac with **[Claude Desktop][claude-download]** (or **Claude Code** if you
  already use it). Linux works; Windows should work but hasn't been tested yet.
* **[Anki][anki-url]**, open while you work.
* **Google Chrome** for card previews (or run `setup` once to get a private
  Chromium).
* An internet connection the first time: AnkiPlus downloads about 500 MB of
  components on first start, then works offline. The OCR model (about 72 MB)
  downloads the first time you read a diagram.

### Install in Claude Desktop (no terminal)

1. Download **`ankiplusmcp-<version>.mcpb`** from the
   [latest release][release-url].
2. In Claude Desktop, open **Settings → Extensions**, drag the file in and
   click **Install**.
3. When asked for **Lecture folders**, pick the folders that hold your lecture
   PDFs. AnkiPlus can read only these, and never changes them.
4. Quit Claude Desktop fully and reopen it. Give the first start a few minutes.

<!-- SCREENSHOT PLACEHOLDER: replace docs/images/install-desktop.png with Settings > Extensions showing AnkiPlus and its Lecture folders picker. -->
<div align="center">
  <img src="docs/images/install-desktop.png" alt="Installing AnkiPlus in Claude Desktop" width="70%">
</div>

5. Add the companion skill, which teaches Claude how to write good cards:
   open **Customize → Plugins**, choose **Add → Add marketplace**, enter
   `Hamza-Xoho/ankiplusMCP`, then install **AnkiPlus skill**. Turn on **Sync
   automatically** for that marketplace and the skill stays up to date by
   itself. It also reaches Claude Code and Cowork on the same account.

Install **AnkiPlus skill**, not the **ankiplusmcp** plugin, in Claude Desktop:
the full plugin carries a second copy of the server, which chat can't run and
which would show up twice in Cowork. If you skip the skill, Claude reads the
same guidance from AnkiPlus when it needs it.

### Install in Claude Code

With [uv][uv-install] installed and Claude Code 2.1.275 or later, run one
command, replacing `~/Lectures` with your lecture folder:

```sh
claude plugin install ankiplusmcp --marketplace Hamza-Xoho/ankiplusMCP --config lecture_folders=~/Lectures
```

That installs the **ankiplusmcp** plugin: the AnkiPlus server and its
companion skill together. Restart Claude Code (or run `/reload-plugins`). The
first start downloads about 500 MB, so give it a few minutes; if `/mcp` shows
AnkiPlus as failed, wait a minute and reconnect it there.

* **More folders:** separate them with commas,
  `--config "lecture_folders=~/Lectures,~/My Drive/BMC"`. Leave the option
  out to let AnkiPlus read the folder Claude Code is working in.
* **Textbooks:** add `--config books_folders=~/Books`.
* **Change them later:** `/plugin configure ankiplusmcp@ankiplusmcp`.
* **Inside Claude Code instead:** `/plugin marketplace add Hamza-Xoho/ankiplusMCP`,
  then `/plugin install ankiplusmcp@ankiplusmcp`, which asks for the folders.

If you installed AnkiPlus with `npx ... init` before, remove that copy first so
Claude Code doesn't run two servers:
`npx -y github:Hamza-Xoho/ankiplusMCP#semver:x uninstall --host claude-code`.

`init` remains the installer for other hosts: `--host` accepts
`claude-desktop`, `codex`, `opencode` and `hermes` (it needs
[Node.js][node-url] 18+ and uv); see
[setup](docs/setup.md#install-and-register). Two more commands help when
something is missing:

```sh
npx -y github:Hamza-Xoho/ankiplusMCP#semver:x doctor   # what's missing, and the command that fixes it
npx -y github:Hamza-Xoho/ankiplusMCP#semver:x setup    # download Chromium for previews and the OCR model ahead of time
```

### Connect Anki

AnkiPlus prepares the cards; a second connector puts them into Anki. Follow
**[Connect Claude to Anki](docs/connect-anki.md)** (about 5 minutes). Then
check it worked by asking Claude:

> List my Anki decks.

If Claude names your real decks, you're set.

### Staying up to date

* **Claude Code (plugin):** open `/plugin`, choose **Marketplaces**, select
  **ankiplusmcp** and turn on auto-update; new releases then arrive by
  themselves. Without it, Claude tells you when a new version is out and
  `/plugin marketplace update ankiplusmcp` fetches it.
* **Claude Code (`init`) and other hosts:** nothing to do. AnkiPlus checks for
  a new release about twice a day, installs it in the background and switches
  over the next time you restart. To stay on one version, install with a tag
  and `--pin`, for example `#v0.3.2 init --pin ...`.
* **Claude Desktop:** the skill updates with its marketplace. For the server,
  Claude tells you when a new version is out. Download the new `.mcpb` from
  the [latest release][release-url] and install it the same way.

Update checks send only AnkiPlus's version number to GitHub. Set
`ANKIPLUSMCP_UPDATES=off` to turn them off. Your workspaces are kept between
versions. Installs from before 0.3.2 need to run `init` once more to start
updating themselves.

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<!-- USAGE EXAMPLES -->
<a id="study-with-it"></a>
## Usage

You don't type commands. Ask Claude in your own words; here are prompts that
work well. Claude asks before changing Anki, and when you're done, **sync
Anki**.

**Make cards from a lecture**

> Use AnkiPlus to read `cardiac-cycle.pdf` in my lecture folder. Start with
> slides 2–8. Check which of my existing Anki cards already cover them, draft
> cloze cards only for the gaps, include slide references, and show me
> front/back previews before adding anything to Anki.

**Reuse your existing deck and fill the gaps**

> Read the learning objectives in this lecture. Search my existing deck and
> suggest cards that already cover them. Draft new cards only for the gaps,
> with useful explanations and the relevant lecture image on the back. Show me
> every proposed card, both sides, and wait for my approval.

**Learn a labelled diagram**

> Find the labelled diagram of the brachial plexus on slide 12. Read its
> labels and propose masks for the main structures. Show me the mask preview
> before saving image-occlusion cards.

**Fix cards that aren't working**

> Fetch my cards tagged `#cardio`, show me how they look, suggest clearer
> wording and better Extras, and show the before/after before applying
> anything.

**Check what you missed**

> Compare the draft cards with the lecture's learning objectives. List the
> gaps, and note any slides we deliberately left out with a reason for each.

**Pick up where you left off**

> List my AnkiPlus workspaces, reopen the cardiac cycle one and show me the
> saved cards and the latest report.

A typical lecture looks like this. It's an example, not a fixed pipeline: ask
for one diagram, a few slides or a whole lecture.

```mermaid
flowchart TD
    A[Read the lecture and its objectives] --> B[Compare with your existing Anki cards]
    B --> C[Pick existing cards to reuse]
    B --> D[Draft cards for the gaps and diagram masks]
    C --> E[Preview everything, both sides]
    D --> E
    E --> F{Approve?}
    F -->|Revise| R[Fix drafts and preview again]
    R --> E
    F -->|Yes| G[Claude adds or unsuspends through the Anki connector]
    G --> H[Claude checks the result; you sync Anki]
```

> [!IMPORTANT]
> Claude can make mistakes, in card content and in matching existing cards.
> The formatting and coverage checks catch structural problems, not wrong
> facts. Read the previews before you approve.

For the full walk-through, see the [worked study workflow](docs/study-workflow.md).

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<!-- TOOLS -->
## Tools

AnkiPlus gives Claude 45 tools. You never call them yourself, but here's what
Claude is working with:

| Group | Tools |
| --- | --- |
| Setup and workspaces | `capabilities`, `get_guidance`, `create_workspace`, `list_workspaces`, `get_workspace` |
| Lecture text and figures | `extract_source`, `read_source`, `search_source`, `get_page_image`, `list_figures`, `get_figure`, `export_figures` |
| Textbook library | `library_status`, `save_library_settings`, `start_overnight_reading`, `library_map`, `search_library`, `read_section`, `list_book_figures`, `get_book_figure` |
| Images and occlusions | `import_image`, `ocr_image`, `build_occlusion`, `prepare_media` |
| Note type and refactors | `get_note_type_kit`, `save_snapshot`, `compare_readback` |
| Cards and targets | `resolve_target`, `save_cards`, `get_cards`, `save_omissions`, `check_cards`, `render_cards` |
| Optional review | `prepare_review`, `submit_review`, `apply_changes` |
| Anki handoff and reporting | `prepare_write`, `record_external_results`, `get_report` |
| Artifacts, jobs and diagnostics | `list_artifacts`, `read_artifact`, `get_image`, `get_job`, `cancel_job`, `measure_usage` |

The [tool reference](docs/tools.md) covers each tool's inputs, results and
limits (500 PDF pages, 500 cards per workspace, 64 MiB files, 20 million image
pixels). AnkiPlus speaks MCP over stdio, opens no network port and needs no API
key of its own.

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<!-- DOCUMENTATION -->
## Documentation

| Guide | For |
| --- | --- |
| [Student guide](docs/students.md) | Installing in Claude Desktop or Claude Code, first prompt, troubleshooting. |
| [Connect Claude to Anki](docs/connect-anki.md) | The second connector that reads and changes your collection. |
| [Worked study workflow](docs/study-workflow.md) | Reusing cards, drafting gaps, reviewing and approving, step by step. |
| [Setup and troubleshooting](docs/setup.md) | Other hosts, preview browser, folders, profiles, updates, offline use. |
| [Tool reference](docs/tools.md) | Every tool's inputs, results, prerequisites and errors. |
| [Companion skill](skills/ankiplusmcp/SKILL.md) | How Claude should choose, write and review cards. |
| [Developer guide](docs/developer-guide.md) | Architecture, testing and releases. |
| [Documentation index](docs/README.md) | Everything else, including legacy and development records. |

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<!-- ROADMAP -->
## Roadmap

- [x] Independent MCP tools for extraction, OCR, occlusion, checks and previews
- [x] One-command `init` for Claude Code, Claude Desktop, Codex, opencode and Hermes
- [x] One-click Claude Desktop extension (`.mcpb`)
- [x] Built-in OCR model (OCRia-nano-1), no Tesseract or Homebrew needed
- [x] Automatic releases and self-updating installs
- [ ] Real screenshots and a short demo video
- [ ] Tested on Windows
- [ ] Verified end to end on Codex, opencode and Hermes
- [ ] Update the Claude Desktop extension in place, when Claude Desktop allows it

See the [open issues][issues-url] for proposed features and known problems.

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<!-- CONTRIBUTING -->
## Contributing

Contributions are very welcome, and you don't need to write code to help:
telling us what went wrong during install, or which prompts gave you bad
cards, is just as useful. [Open an issue][issues-new-url] with what you tried.

To contribute code:

1. Fork the project
2. Create a branch (`git checkout -b feature/better-masks`)
3. Set up and run the checks:
   ```sh
   python3 -m venv .venv
   .venv/bin/pip install -e '.[dev]'
   .venv/bin/python -m playwright install chromium
   ./scripts/check.sh
   ```
4. Commit your changes and add a line under `## Unreleased` in
   [CHANGELOG.md](CHANGELOG.md)
5. Push the branch and open a pull request

You'll need Python 3.12+ and Node 18+. The server is in `src/ankiplusmcp/` and
the installer in `launcher/`. Releases are published automatically when a
change merges to `main`. The [developer guide](docs/developer-guide.md) covers
the architecture, tests and release process; [AGENTS.md](AGENTS.md) lists the
rules for AI coding agents working on the repo.

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<!-- LICENSE -->
## License

Distributed under the MIT License. See [LICENSE][license-url] for details.

PyMuPDF, a dependency, is AGPL-licensed (commercial licences are sold
separately), and the OCRia-nano-1 model is free for personal use and research;
see the [licence notes](docs/setup.md#licences).

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<!-- CONTACT -->
## Contact

Hamza ([@Hamza-Xoho](https://github.com/Hamza-Xoho)): questions, bugs and ideas
are best as a [GitHub issue][issues-new-url].

Project link: <https://github.com/Hamza-Xoho/ankiplusMCP>

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<!-- ACKNOWLEDGMENTS -->
## Acknowledgments

* [Anki](https://apps.ankiweb.net/), the spaced-repetition app that makes all of this worth doing
* [AnkiMCP](https://ankimcp.ai/) and [AnkiConnect](https://ankiweb.net/shared/info/2055492159), which connect Claude to Anki
* [OCRia-nano-1](https://huggingface.co/llamaindex/OCRia-nano-1) by LlamaIndex, and [liteparse](https://pypi.org/project/liteparse/)
* [PyMuPDF](https://pymupdf.readthedocs.io), [Playwright](https://playwright.dev) and [Pillow](https://python-pillow.org)
* [Model Context Protocol](https://modelcontextprotocol.io) and [Claude](https://claude.ai)
* [Lecture2Cards](https://github.com/Hamza-Xoho/Lecture2Cards), where this project started. Its `cards` CLI and `/ankiv2` workflow are still here; see the [legacy guide](docs/legacy/README.md)
* [Best-README-Template](https://github.com/othneildrew/Best-README-Template), the layout of this README
* [Shields.io](https://shields.io) for the badges

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<!-- MARKDOWN LINKS & IMAGES -->
[release-shield]: https://img.shields.io/github/v/release/Hamza-Xoho/ankiplusMCP?style=for-the-badge&color=2563eb
[release-url]: https://github.com/Hamza-Xoho/ankiplusMCP/releases/latest
[ci-shield]: https://img.shields.io/github/actions/workflow/status/Hamza-Xoho/ankiplusMCP/ci.yml?branch=main&style=for-the-badge&label=CI
[ci-url]: https://github.com/Hamza-Xoho/ankiplusMCP/actions/workflows/ci.yml
[license-shield]: https://img.shields.io/github/license/Hamza-Xoho/ankiplusMCP?style=for-the-badge
[license-url]: https://github.com/Hamza-Xoho/ankiplusMCP/blob/main/LICENSE
[python-shield]: https://img.shields.io/badge/python-3.12%2B-3776AB?style=for-the-badge&logo=python&logoColor=white
[mcp-shield]: https://img.shields.io/badge/MCP-server-111111?style=for-the-badge
[mcp-url]: https://modelcontextprotocol.io
[claude-shield]: https://img.shields.io/badge/Claude-Desktop%20%7C%20Code-D97757?style=for-the-badge&logo=claude&logoColor=white
[claude-url]: https://claude.ai/download
[claude-download]: https://claude.ai/download
[anki-url]: https://apps.ankiweb.net/
[ankimcp-url]: https://ankimcp.ai/
[issues-url]: https://github.com/Hamza-Xoho/ankiplusMCP/issues
[issues-new-url]: https://github.com/Hamza-Xoho/ankiplusMCP/issues/new/choose
[product-screenshot]: docs/images/demo.png
[python-badge]: https://img.shields.io/badge/Python-3776AB?style=for-the-badge&logo=python&logoColor=white
[python-url]: https://www.python.org/
[mcp-sdk-badge]: https://img.shields.io/badge/MCP%20Python%20SDK-111111?style=for-the-badge
[mcp-sdk-url]: https://github.com/modelcontextprotocol/python-sdk
[pymupdf-badge]: https://img.shields.io/badge/PyMuPDF-1F6FEB?style=for-the-badge
[pymupdf-url]: https://pymupdf.readthedocs.io
[ocria-badge]: https://img.shields.io/badge/OCRia--nano--1-FFD21E?style=for-the-badge&logo=huggingface&logoColor=black
[ocria-url]: https://huggingface.co/llamaindex/OCRia-nano-1
[playwright-badge]: https://img.shields.io/badge/Playwright-2EAD33?style=for-the-badge&logo=playwright&logoColor=white
[playwright-url]: https://playwright.dev
[pillow-badge]: https://img.shields.io/badge/Pillow-306998?style=for-the-badge
[pillow-url]: https://python-pillow.org
[node-badge]: https://img.shields.io/badge/Node.js-5FA04E?style=for-the-badge&logo=nodedotjs&logoColor=white
[node-url]: https://nodejs.org/
[uv-badge]: https://img.shields.io/badge/uv-DE5FE9?style=for-the-badge&logo=uv&logoColor=white
[uv-url]: https://docs.astral.sh/uv/
[uv-install]: https://docs.astral.sh/uv/getting-started/installation/
