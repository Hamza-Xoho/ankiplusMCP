# Connect Claude to Anki

AnkiPlus prepares cards but never touches your Anki collection. To let Claude
search your decks, add the cards you approve and unsuspend existing ones, give
Claude a second connector: an **Anki MCP**. AnkiPlus is tested alongside
[AnkiMCP](https://ankimcp.ai/), which is free for local use.

Whichever route you choose, **Anki must be open** while Claude works with your
cards, and you should **sync Anki** afterwards.

The steps below follow AnkiMCP's own guide,
[Connect Claude to Anki](https://ankimcp.ai/docs/how-to/connect-claude/),
checked on 2026-11-29. If a step there differs, follow their guide.

## Claude Desktop (simplest, free, this computer only)

1. Install [Anki](https://apps.ankiweb.net/) and open it.
2. In Anki, go to **Tools → Add-ons → Get Add-ons…**, enter code
   `2055492159` (AnkiConnect), click **OK** and restart Anki. Opening
   <http://localhost:8765> in a browser should show the word `AnkiConnect`.
3. Download the latest AnkiMCP `.mcpb` file from the
   [AnkiMCP releases page](https://github.com/ankimcp/anki-mcp-server/releases).
4. In Claude Desktop, open **Settings → Extensions**, drag the file in and
   click **Install**. Then quit Claude Desktop fully and open it again.

## Claude Code (terminal)

1. Install [Anki](https://apps.ankiweb.net/) 25.07 or newer and open it.
2. In Anki, go to **Tools → Add-ons → Get Add-ons…**, enter code
   `124672614` (the AnkiMCP add-on), click **OK** and restart Anki. Its server
   starts by itself at `http://127.0.0.1:3141/`.
3. In a terminal:

   ```sh
   claude mcp add --scope user --transport http anki http://127.0.0.1:3141/
   ```

## Claude on the web and on your phone

claude.ai runs in the cloud, so it needs AnkiMCP's tunnel, which has a free
tier and requires an AnkiMCP account. See the **Claude Web** tab of
[their guide](https://ankimcp.ai/docs/how-to/connect-claude/). AnkiPlus
itself runs only on your computer, so lecture extraction and previews still
need Claude Desktop or Claude Code.

## Check it worked

With Anki open, ask Claude: **"List my Anki decks."** If it names your real
decks, both halves are connected. Then try the first study prompt in the
[student guide](students.md#4-try-it).

## If Claude can't reach Anki

- Is Anki open? Every route relays to the Anki app on your computer.
- Desktop route: open <http://localhost:8765>. No `AnkiConnect` text means the
  add-on is missing; reinstall code `2055492159` and restart Anki.
- Claude Code route: check **Tools → AnkiMCP Server Settings…** in Anki, and
  run `claude mcp list` to see whether `anki` is connected.
- Another Anki MCP works too. AnkiPlus only prepares payloads; the companion
  guidance tells Claude to use whatever Anki tools your host provides.
