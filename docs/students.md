# Student guide: set up AnkiPlus in Claude

About 15 minutes, most of it waiting for a download. You do not need to know
how to code.

AnkiPlus lets Claude read your lecture PDFs and turn them into Anki cards that
you can preview before anything reaches Anki. It runs on your computer and only
reads the folders you choose.

## 1. What you need

- **Claude Desktop** on a Mac ([download](https://claude.ai/download)), or
  **Claude Code** if you already use it. Windows should work but has not been
  tested yet; please report what happens.
- **Anki** ([download](https://apps.ankiweb.net/)).
- **Google Chrome**, for card previews. If you don't use Chrome, see
  [Optional extras](#5-optional-extras).
- A decent internet connection the first time: AnkiPlus downloads about
  500 MB of components on its first start. After that it starts offline.

## 2. Install AnkiPlus

### Claude Desktop

1. Download **`ankiplusmcp-<version>.mcpb`** from the
   [latest release](https://github.com/Hamza-Xoho/ankiplusMCP/releases/latest).
2. In Claude Desktop, open **Settings → Extensions**, drag the file into the
   window and click **Install**.
3. When asked for **Lecture folders**, choose the folders that hold your
   lecture PDFs and notes (for example your Google Drive lectures folder).
   AnkiPlus can read files only inside these folders and never changes them.
   You can change them later in the extension's settings.
4. Quit Claude Desktop fully and open it again. The first start downloads
   components, so give it a few minutes before the tools appear.

5. Add the companion skill, which teaches Claude how to write good cards.
   Open **Customize → Plugins**, choose **Add → Add marketplace**, type
   `Hamza-Xoho/ankiplusMCP` and confirm. Then install **AnkiPlus skill** from
   that marketplace and turn on **Sync automatically** so it stays up to date.
   Pick **AnkiPlus skill**, not **ankiplusmcp**: the second one is the Claude
   Code version and would add a second copy of the server.

If you skip step 5, Claude still reads the same guidance from AnkiPlus when it
needs it, just less reliably.

### Claude Code

Install [uv](https://docs.astral.sh/uv/getting-started/installation/), then
run this in a terminal (Claude Code 2.1.275 or later):

```sh
claude plugin install ankiplusmcp --marketplace Hamza-Xoho/ankiplusMCP --config lecture_folders=~/Lectures
```

Replace `~/Lectures` with your lecture folder. For several folders, separate
them with commas inside one pair of double quotes:
`--config "lecture_folders=~/Lectures,~/My Drive/BMC"`. This one plugin brings
both the AnkiPlus server and its companion skill. Restart Claude Code. The
first start downloads components, so give it a few minutes; if `/mcp` lists
AnkiPlus as failed, wait a minute and reconnect it there.

To change folders later, run `/plugin configure ankiplusmcp@ankiplusmcp` in
Claude Code. To get updates automatically, open `/plugin`, choose
**Marketplaces**, select **ankiplusmcp** and turn on auto-update.

Already installed AnkiPlus with the older `npx ... init` command? Remove it
first with `npx -y github:Hamza-Xoho/ankiplusMCP#semver:x uninstall --host claude-code`,
so Claude Code doesn't start two copies.

## 3. Connect Anki

AnkiPlus prepares cards; a second connector puts them into Anki. Follow
[Connect Claude to Anki](connect-anki.md) (about 5 minutes). Keep Anki open
while you work.

## 4. Try it

Start a new chat and paste this, with your own file name:

> Use AnkiPlus to read `cell-biology.pdf` in my lecture folder. Start with
> slides 2–8. Check which of my existing Anki cards already cover them, draft
> cloze cards only for the gaps, include slide references, and show me
> front/back previews before adding anything to Anki.

Claude asks before it changes Anki. When you're done, **sync Anki**.

More examples: the [README](../README.md#study-with-it) and the
[worked study workflow](study-workflow.md).

## 5. Optional extras

- **Labelled diagrams (OCR).** Reading the labels on diagrams for
  image-occlusion cards needs nothing extra. The first time, AnkiPlus downloads a
  small OCR model (about 72 MB), so be online for that first diagram, or run
  `npx -y github:Hamza-Xoho/ankiplusMCP#semver:x setup` ahead of time.
- **Previews without Chrome.** Run
  `npx -y github:Hamza-Xoho/ankiplusMCP#semver:x setup` once to download a
  private Chromium (needs Node.js and uv).

### Use your textbooks

AnkiPlus can also read your textbook PDFs, to explain cards better or to make
cards straight from a book section ("card the pharynx section from Gray's").
It only reads them and never changes or uploads them.

1. **Choose your Books folder.** In Claude Desktop, open **Settings →
   Extensions → AnkiPlus** and pick the folder with your textbooks in the
   **Books folder** field. In Claude Code, run
   `/plugin configure ankiplusmcp@ankiplusmcp`, pick your textbooks folder under
   **Books folder**, then run `/reload-plugins`. (Installed with `init`? Run
   your `init` command again with `--books ~/Textbooks` added.)
2. **Say "set up my textbooks"** in a new chat. Claude asks a few quick
   questions, such as whether you study from slides, books or both.
3. **Click Allow.** Claude starts reading your books while you're there. If your
   Mac asks whether AnkiPlus may read the folder, click **Allow**. A "Background
   item added" notice is normal: that's the small helper that keeps reading.
4. **Leave your laptop charging tonight.** You can use your books straight
   away; on a Mac, AnkiPlus reads them fully overnight while the laptop is on
   the charger. Claude tells you how far it has got.

If your books are in **Google Drive**, they need to be on your Mac, not only in
the cloud. In Finder, right-click the Books folder and choose **Make available
offline**. Claude tells you if a book is still waiting to download. Once a
book has downloaded, AnkiPlus keeps its own copy in its data folder, so it can
still read the book if Drive later takes it back online-only. The copies take
about as much space as the books themselves, and AnkiPlus
stops copying if your disk would drop below 10 GB free.

## 6. Updating

- **Claude Code:** turn on auto-update once (`/plugin`, **Marketplaces**,
  **ankiplusmcp**) and new versions arrive by themselves. Without it, Claude
  tells you when one is out, and `/plugin marketplace update ankiplusmcp`
  followed by `/reload-plugins` fetches it.
- **Installs made with `npx ... init`** (other hosts, or older Claude Code
  installs): nothing to do. AnkiPlus checks for a new version about twice a
  day, installs it in the background and switches to it the next time you
  restart. If an update ever fails, Claude tells you the one command to run.
  To stay on one version instead, install with a version tag and `--pin`, for
  example `npx -y github:Hamza-Xoho/ankiplusMCP#v0.3.2 init --pin ...`.
- **Claude Desktop:** when a new version is out, Claude tells you once. Download
  the new `.mcpb` from the
  [latest release](https://github.com/Hamza-Xoho/ankiplusMCP/releases/latest)
  and install it the same way (Claude Desktop does not let extensions installed
  from a file update themselves). The companion skill updates with its
  marketplace.

To check for updates AnkiPlus asks GitHub for the latest release number. It
sends only its own version number, nothing about you or your files. Set `ANKIPLUSMCP_UPDATES=off` in the
server's environment to turn checks and updates off.

Your workspaces (drafts, previews, reports) are kept between versions.

## 7. If something goes wrong

| What you see | What to do |
| --- | --- |
| No AnkiPlus tools in Claude | Quit Claude fully and reopen. On the first start, wait a few minutes for the download. |
| "Source is outside configured readable roots" | The file is outside your lecture folders. Add its folder in the extension settings (Desktop) or with `/plugin configure ankiplusmcp@ankiplusmcp` (Claude Code). |
| A Google Drive file can't be read | It's online-only. In Finder, right-click it and choose **Make available offline**. |
| Claude can't see your decks | See [If Claude can't reach Anki](connect-anki.md#if-claude-cant-reach-anki). |
| Previews fail | Install Google Chrome, or see [Optional extras](#5-optional-extras). |
| OCR is unavailable | Connect to the internet once so the OCR model can download, or run `setup`, then restart Claude. |

Still stuck? [Open an issue](https://github.com/Hamza-Xoho/ankiplusMCP/issues/new/choose)
and include what you tried. Claude Code users can add the output of
`npx -y github:Hamza-Xoho/ankiplusMCP#semver:x doctor`.
