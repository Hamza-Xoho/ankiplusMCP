"""Every sentence the library shows a student: plain words, at most one action, no internals."""
from __future__ import annotations

import os


def _books(n: int) -> str:
    return "Your book is" if n == 1 else f"Your {n} books are"


def ready(n_books: int, tonight: bool = False) -> str:
    text = f"{_books(n_books)} ready to search."
    if tonight:
        text += f" I'll read {'it' if n_books == 1 else 'them'} properly tonight while your laptop is charging."
    return text


def headings_only(n_books: int) -> str:
    return (f"{'One book has' if n_books == 1 else f'{n_books} books have'} only headings to search for now. "
            "I'll read the full text when you need it.")


def found(n_books: int, n_pages: int) -> str:
    return f"I found {n_books} {'book' if n_books == 1 else 'books'}, about {n_pages:,} pages."


def not_downloaded(title: str) -> str:
    return (f"Google Drive hasn't downloaded {title} onto this Mac yet. In Finder, right-click the Books "
            "folder and choose Make available offline, then ask me again.")


def unreachable(folder: str) -> str:
    return f"I couldn't reach your {folder} folder just now. Check that it's connected, then ask me again."


def missing(title: str) -> str:
    return f"{title} is no longer in your Books folder. Put it back if you still want me to use it."


def unreadable(title: str) -> str:
    return f"I couldn't open {title}. Save a fresh copy of it into your Books folder, then ask me again."


def access_denied(title: str) -> str:
    return (f"Your Mac stopped me from reading {title}. In System Settings, open Privacy & Security "
            "and allow AnkiPlus to read the Books folder.")


def no_folder() -> str:
    if os.environ.get("ANKIPLUSMCP_INSTALL") == "mcpb":  # read at call time: Claude Desktop extension install
        return ("You haven't chosen a Books folder yet. In Claude Desktop, open Settings, then Extensions, "
                "then AnkiPlus, and pick it in the Books folder field.")
    if os.environ.get("ANKIPLUSMCP_INSTALL") == "plugin":  # Claude Code plugin install
        return ("You haven't chosen a Books folder yet. In Claude Code, run /plugin configure ankiplusmcp@ankiplusmcp, "
                "pick your textbooks folder under Books folder, then run /reload-plugins.")
    return ("You haven't chosen a Books folder yet. Run the init command you installed AnkiPlus with again, "
            "keeping your lecture folders and adding --books followed by your textbooks folder, then restart Claude.")


def conflict_rule_missing() -> str:
    return "I don't know yet which to follow when your slides and a book disagree: the slides, the book, or ask you each time."


def reading_estimate(seconds: float) -> str:
    hours = round(seconds / 3600)
    if seconds < 1800 or hours < 1:
        return "under an hour"
    return "about 1 hour" if hours == 1 else f"about {hours} hours"


def setup_needed() -> str:
    return "Your library isn't set up yet. Answer a few quick questions about how you study to finish it."


def parsing_now(title: str, first: int, last: int) -> str:
    pages = f"page {first}" if first == last else f"pages {first}–{last}"
    return f"I'm reading {pages} of {title} now. Ask me again in a minute or two."


def chapter_failed() -> str:
    return "I couldn't read this chapter's pages yet. I'll try again later."


def chapters_unreadable(title: str) -> str:
    return f"I couldn't read some pages of {title} yet. I'll try again later."


def ocr_missing(title: str) -> str:
    return (f"I can't read the scanned pages of {title} until AnkiPlus's text-reading engine is installed. "
            "Reinstall AnkiPlus, then I'll try again.")


def pages_without_text() -> str:
    return "Some pages here have no readable text yet, so I left them out."


def still_pending(title: str) -> str:
    return f"I'm still mapping {title}. Ask me again in a moment."


def unknown_book(query: str, titles: list[str]) -> str:
    shown = "; ".join(titles[:5])
    if not titles:
        return f'No book matches "{query}", and your library has no books yet.'
    return f'No book matches "{query}". Your books include: {shown}.'


def ambiguous_book(query: str, titles: list[str]) -> str:
    return f'More than one book matches "{query}": {"; ".join(titles[:5])}.'


def unknown_figure() -> str:
    return "That book has no figure with that id."


def unknown_section() -> str:
    return "That book has no section with that id."


def section_too_long(n_pages: int) -> str:
    return f"That section is {n_pages} pages long. Pick a smaller part from its sub-headings."


def range_too_long(n_pages: int) -> str:
    return f"That range is {n_pages} pages long. Ask for at most 300 pages at a time."


def bad_pages() -> str:
    return "I couldn't read that page range."


def page_not_found(printed: int) -> str:
    return f"I can't find printed page {printed} in that book."


def nothing_to_read() -> str:
    return "Tell me which section or pages to read."


def getting_ready(done: int, total: int) -> str:
    if done == 0:
        return "I'm still getting your books ready. Ask me again in a minute."
    those = "that one" if done == 1 else f"those {done}"
    return f"I'm still getting your books ready: {done} of {total} done. You can already search {those}."


def still_fetching(title: str) -> str:
    return f"Google Drive is still fetching {title}. I'll try again shortly."


def overnight_ready() -> str:
    return ("I've set up overnight reading. If your Mac asks whether AnkiPlus can access files in Google Drive "
            "or a folder, click Allow. You may also see a notice that a background item was added; that's this.")


def overnight_fallback() -> str:
    return "I couldn't set up overnight reading on this Mac, so I'll read your books while Claude is open instead."
