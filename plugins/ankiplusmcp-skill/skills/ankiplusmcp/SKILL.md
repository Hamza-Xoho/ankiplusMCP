---
name: ankiplusmcp
description: Companion for Anki work with AnkiPlus MCP and an Anki MCP. Use it whenever the user wants flashcards made from a lecture, slides, notes or a diagram; wants existing or AnKing/AnkiHub cards found and unsuspended for a lecture; wants their own cards reviewed, fact-checked or given better backs/Extra sections; or hands over a reviewed batch of card edits to apply. Use it even when they just say "card this", "fix my cards" or "what do I already have for this lecture".
---

# AnkiPlus companion

The point of every Anki task is durable recall of what the learner actually needs,
for the least review time. That usually means reusing a good existing card before
writing a new one, making each card test one clear thing, and putting the
understanding (the why) on the back where it helps without being needed to answer.

Two servers share the work. **AnkiPlus** handles sources and local artifacts:
extraction, page images, OCR, figures, occlusion building, draft workspaces,
mechanical checks, renders and write payloads. It cannot see or change the
collection. The **Anki MCP** reads, searches and changes the collection. Neither
imposes a pipeline: choose the tools that fit the request, and use the current
tool schemas for exact arguments.

These instructions describe judgement, not a procedure. Where they don't cover a
situation, reason from the goal above and from what the user asked.

## Recognise the job

Requests usually fall into one or more of these. They mix freely (a lecture build
often includes unsuspensions; a review often ends in an apply), so treat them as
lenses, not modes.

- **Build from a source.** A lecture, slide range, pasted notes or a topic. Find
  what the source requires the learner to know, cover it with existing cards where
  they're suitable, and author only the gaps.
  Read [selection](references/existing-card-selection.md) before matching existing
  cards and [card quality](references/card-quality.md) before authoring.
- **Select existing cards.** "What do I already have for L12?", "unsuspend the
  AnKing cards for this". Related cards beyond the lecture are suggested for the
  user to pick, not unsuspended. See [selection](references/existing-card-selection.md).
- **Review and improve existing cards.** Fact-check fronts, enrich thin Extras,
  fix ambiguity or leakage, tidy formatting. See
  [reviewing cards](references/reviewing-existing-cards.md).
- **Apply a prepared change set.** Edits that were drafted and reviewed elsewhere
  (another chat, a JSON file, a handoff note). The reasoning is already done; the
  job is safe, verified execution. See the apply section of
  [reviewing cards](references/reviewing-existing-cards.md).
- **Refactor an existing deck.** "Bring my old cards up to the new style",
  "refactor my L004 deck". Whole lectures of the student's own cards reworked to
  the current standard, with a pilot first and study history protected. See
  [refactoring a deck](references/refactoring-a-deck.md).
- **Diagrams.** Identifying structures on an image calls for image occlusion; read
  [diagrams](references/diagram-cards.md).
- **Textbooks.** When the student has a textbook library, a book can improve the
  backs of slide-based cards or be the source itself ("card the pharynx section
  from Gray's"). Setup, reading and conflicts between slides and a book are in
  [textbook library](references/textbook-library.md).

If a request doesn't fit any of these, say what you take it to mean and go ahead
on that reading.

## The note type and its look

New cards are written on a cloze note type whose look matches [card quality](references/card-quality.md).
`get_note_type_kit` holds AnkiPlus Cloze: that look as fields, templates and
CSS ready for the Anki MCP's `create_model`. On a student's first build, check
their note types once:

- **No cloze type of their own** (only Anki's built-in ones, or none): create
  AnkiPlus Cloze and use it. This only adds a note type, so nothing they have
  changes; tell them you did.
- **Their own cloze type:** leave it alone and use it, unless they'd like the
  new look. Then offer, once, to use AnkiPlus Cloze for new cards or to restyle
  theirs. Restyling changes how every card of that type looks, not its fields or
  history: save their current CSS in the workspace first, show one card before
  and after, and update only with their OK. Keep any of their own additions
  (add-on scripts, night-mode tweaks) that the new CSS would drop.
- **Already AnkiPlus-styled:** pass its CSS to `get_note_type_kit` as
  `existing_css`; if it isn't up to date, mention the newer look once.

Cards built with an older version of this skill are not changed by an update.
If the student's decks look older than the current style, you may mention once
that their note type can be restyled and their lectures refactored
([refactoring a deck](references/refactoring-a-deck.md)), and leave it at that
if they don't want it. Previews of new cards should use the note type's own
templates and CSS (`render_cards` accepts them).

## A lecture build at a glance

The shape most builds take, as a reminder rather than a procedure: read the source
once and list what it teaches (that list is the ceiling); search the collection for
each requirement (existing cards first); draft only the gaps, in the AnKing look
with a figure on the back where one helps; save, check and look at a preview of
the new cards; write; read back; report. With Books set up, use them on every
build for backs, thin topics and figures. A build needs [selection](references/existing-card-selection.md) and
[card quality](references/card-quality.md); open the diagram or textbook references
only when the lecture has diagrams or the student has Books. Read each reference
once and take what you need from it instead of printing it again later.

## What stays true across jobs

**The source is the authority for content.** Preserve its terminology, scope,
qualifications, hedges and units. Don't invent content for a source you couldn't
read (a cloud-only or scanned file with no text): say so instead. Outside
knowledge is welcome where it helps understanding, especially on backs, but keep it
distinguishable from what the source says. When the source, an existing card and
standard references disagree, surface the disagreement with your confidence
rather than silently picking one.

**Coverage means what the card actually asks.** Judge the question and its answer
as a learner sees them. A fact that appears only in Extra, or a keyword that
matches, is not tested coverage.

**Review history is valuable.** Cards with history are the learner's investment,
and that history belongs to the question the card asks. Prefer editing in place
over replacing, and keep cloze numbers stable (renumbering re-maps existing cards
to different questions). Adding a cloze number creates a new card; removing one
leaves its card empty. If an edit changes what a card actually asks, its old
history no longer describes the new question: say so, and let the user choose
between keeping it, resetting that card, or retiring it. Leave scheduling, decks, tags, suspension state
and note types alone unless the task is about them. Deleting is a last resort and
needs an explicit request; suspending and tagging is the usual way to retire a card.

**Respect the user's conventions and shared content.** Follow their tag scheme, note
types and deck structure. A lecture's new notes go in a deck of their own unless
the user's structure or request says otherwise; don't fold them into a parent or
discipline deck to get around a tool limit. If the Anki MCP can't create the usual path (some limit deck depth),
create the lecture's deck at a depth it accepts, named the user's way, and tell the
user where to drag it. Confirm the target deck exists before generating a write,
and don't save a workaround to memory or notes as the user's convention. Shared decks (AnKing,
AnkiHub-linked notes) are not the place for personal edits: propose unsuspending
or a personal supplement instead.
Note IDs and card IDs differ; suspension and unsuspension take card IDs.

**Authorization comes from the user.** Do what they asked. If they asked to see
changes first, show them and wait; that requirement survives interruptions and
revisions. A local review, a passing check or a prepared write plan is not
approval. When the user has authorized writes, don't ask again for each batch.

**Verify by readback.** After writing, re-read what changed and compare it with what
was intended. A response count or "ok" alone doesn't prove a write. After a timeout
or ambiguous result, inspect the collection for the exact content before retrying,
so nothing is duplicated. If Anki is unreachable, you can still draft locally, but
don't claim anything about the collection.

## Keep the work proportionate

Read the source once per version and come back to specific pages rather than
re-reading the whole thing. Batch related searches, fetch only the fields needed to
judge a candidate, and don't dump the collection. If a search stays unmanageably
broad after a sensible synonym pass, report the uncertain gap instead of widening
forever. Reviewers, OCR and renders are tools for a named uncertainty, not steps to
run every time. Zero new cards is a legitimate result; a card count or tier
percentage is never a target.

Every round trip carries the whole conversation, so a few full turns cost less
than many small ones. Where tools load on demand, load the ones you expect to need
together. Run independent work in parallel (workspaces and extractions for several
lectures, unrelated searches), but keep edits to one workspace, and writes that
depend on each other, in sequence. Write a batch once its decisions are made.
Don't re-fetch what search already returned; fetch full fields only when you need
them to judge what a card asks (for shared-deck notes, full note info is mostly
long tag lists).

Existing cards are the biggest source of context bloat, so inspect them lightly.
Judge a card from its field text, not from a rendered preview: a rendered card
carries the whole note type's styling and scripts, often tens of thousands of
characters, and every later turn re-reads it. Render one only when how it looks is
the question, one card at a time. Search with a narrow query that names the concept
in the field that holds it, scoped to the relevant deck or tag, and look at the ids
or a short snippet first; read full fields only for a shortlist. Broad one-word
searches over a large shared deck return hundreds of notes and are not worth
reading in full: narrow them or page through them. Use whatever the installed
tool offers to return less per note. Try the main path before any fallback; a fallback
that helped last time is not a reason to run it first.

Keep a compact record of decisions as you go, so a later turn or a new session can
resume without redoing work. For builds, a row per requirement works well:
requirement | source page | existing card IDs | new note IDs, or gap and reason excluded.
For reviews, a before/after per note with a one-line reason.

Stop when each requirement is covered, deliberately excluded or explicitly
unresolved. If a correction loop isn't converging after a couple of passes, report
the card as unresolved rather than restarting the batch.

## AnkiPlus mechanics worth knowing

- Workspaces are addressed by explicit ID, and edits need the current revision.
  Re-read the workspace after a job or artifact-producing call; a `STALE` error
  means refresh, not bypass.
- `extract_source`, `export_figures`, `ocr_image` and `render_cards` return jobs:
  follow `get_job` to a terminal state before using the result. Text can be ready
  before figures; starting on it early is fine, but come back for the figures
  before deciding what the build needs.
- `save_cards` replaces the local card set, so include the cards you meant to keep.
  Pass `expected_revision: "latest"` when the call carries the whole set; jobs and
  renders advance the revision, and a stale number would make you regenerate the
  whole payload. Use the number when you are merging into cards you just read.
- `list_figures` is compact by default (ids, labels, quality). Choose figures from
  that, then call `get_figure` for the few you use; ask for `detail: "full"` only
  if you need every label's position.
- `prepare_write` produces payloads; it does not touch Anki. Send them through the
  Anki MCP and keep the actual responses.
- Keep snapshots of existing notes (for previews) separate from new-note drafts:
  their default action is `create`, and sending them would duplicate notes.
- Mechanical checks catch format problems, not factual errors.
- `get_guidance` serves optional rubrics. Some carry older house-style rules (fixed
  quotas, mandatory reviewer panels); take what's useful and ignore the mandates.

## Report

Lead with what happened, then what needs the user. Keep these apart: existing
cards already active, cards unsuspended, notes edited, new notes and the cards
they generated, items skipped or held (with why), and anything proposed but not
executed. Name unresolved gaps and suspected source errors. If the user has a step
to do, such as dragging a lecture deck into place, say exactly what and where.
After writes, remind the user to sync Anki.

Close a build in a few turns, not many: the report, the tracker or memory updates
and the decision record are independent of each other, so write them together.
Where the user keeps a tracker or notes location, use the one you were told or
that memory records instead of searching for it.

Include the build's decision record with the report: in the report file if you
write one, otherwise as a compact table in chat, so a later "adjust this lecture"
can start from it instead of searching again.
