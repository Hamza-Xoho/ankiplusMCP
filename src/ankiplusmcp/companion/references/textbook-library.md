# Textbook library

The library lets a student's own textbooks either improve cards built from slides
or be the source themselves. It only reads the folders the student chose; it never
uploads anything and never adds a folder on its own.

## Setup

When `library_status` says setup is needed, set it up as a short, friendly chat,
one question at a time, in everyday words: what they study from (slides, textbooks
or both); where their textbooks are; if both, which one their exam follows when
the slides and a book disagree; and whether deck and tag names should copy what
their Anki already does. If it helps, ask what they're studying now and save it
as `current_subjects`; that decides which books are read first. Ask only what's
still unknown. A later "change my
settings" or "I got a new textbook" reruns just that part.

No tool can choose the books folder. It is picked in the host: in Claude Desktop,
Settings → Extensions → AnkiPlus → Books folder; in Claude Code, by running
the `init` command they installed with again, keeping their `--source-root`
lecture folders and adding `--books <folder>`, then restarting (init rebuilds the
server entry from the flags it's given, so leaving the lecture folders out drops
them). Tell the student where, then confirm what `library_status` finds.

Save the answers with `save_library_settings`. Then, while the student is still
there, call `start_overnight_reading` and tell them to click Allow if their Mac
asks for access, and that a "background item added" notice is expected. Nobody is
awake at night to click Allow, which is why this happens now.

Only promise what `library_status` says is true: "ready to search" is different
from "headings now, full text tonight". The library's results carry `message` and
`needs_you` sentences written for the student; pass them on as they are, one
action at a time. Keep codes, ids, file paths and internals out of what the
student sees.

## Reading the library

Start from the map (`library_map`) or a search (`search_library`), then read only
the sections a requirement needs with `read_section`. Don't page through whole
chapters to be thorough; the headings usually tell you where to look. A section
that hasn't been read in full yet is read when you ask for it, so book work never
needs to wait for the night: `read_section` may answer that it's reading those
pages now (`parsing: true`) and to ask again shortly. That is not missing
content; come back for it before deciding what the section says.

Cite books as `Book Ed p. <printed>` (for example "Gray's 3e p. 1051"), using the
printed page from the `[p. N]` markers, not the PDF page. Where a page has no
printed number, say that the number is the PDF page.

Book figures come from `list_book_figures`; `get_book_figure` puts one into the
workspace, where `get_image`, `ocr_image` and `build_occlusion` work on it as on
any lecture figure. [Diagrams](diagram-cards.md) applies.

## Slides mode: the lecture is the source

The slides decide every front, as in any lecture build, and set the ceiling (see
[card quality](card-quality.md)). When the student has Books, use them on every
build, not only when asked: they improve the backs (the mechanism, the context,
the why, cited in the footer), finish a topic the slides cover thinly, and supply
figures. A book figure may replace a weak slide image when it shows the same
thing, and a labelled book figure is often the best base for an occlusion. Search
for the lecture's topics once, read the few sections the cards need, and pick one
or two things per card; the rest of the section stays in the book.

When the slides and a book disagree, follow the saved `conflict_rule`. With
`slides`, the front follows the slides and the back carries a short cited flag
("Gray's 3e p. 1051 gives the vagus; the slides give the cranial accessory. Check
what your exam expects."). With `book`, the reverse. With `ask`, ask the student.
Either way, list every conflict in the report.

## Book mode: a book section is the source

Resolve the section the student names through the map; that heading range is the
ceiling. Before writing anything, show a plan from the headings: the sub-headings,
a rough card count for each, and what you'd leave out as detail. Wait for "go" or
"trim".

A textbook holds far more than an exam asks. What usually earns a card: bold or
defined terms, clinical boxes, tables, labelled figures (as occlusions) and the
main relationships (supply, drainage, relations, actions). Comprehensive detail
stays out unless the student asks for it. Other books may still enrich the backs;
when they disagree with the source book, the saved `conflict_rule` applies here
too (book-mode students default to `book`).

Extras follow [card quality](card-quality.md): a short why, a case or image where
it helps, then the page cite. A textbook makes it easy to paste a paragraph; don't.
