# Refactoring an existing deck

A refactor brings cards the student already has up to the current standard:
the look and back style in [card quality](card-quality.md), the source as the
ceiling, and a figure where one helps. It is the review job in
[reviewing cards](reviewing-existing-cards.md) applied to whole lectures, with
more at stake, because these cards carry study history. Start one only when the
student asks ("refactor my L004 deck", "bring my old cards up to the new
style"), and agree the scope first: which decks or lectures, and whether only
their own notes (shared decks such as AnKing are not edited; propose
unsuspending or a personal supplement instead).

## Pilot, then batches

Do one lecture first and show the student a before and after of every changed
note: a page, a table or a rendered sample, whatever suits the size. Their OK
on the pilot covers the same kinds of change (formatting, Extras, splits, gap
cards) in every later batch. Then work through the rest a few lectures at a
time, ideally lectures that share textbooks, so each conversation stays short.
If several sessions work at once, let them draft in parallel but write to the
collection one at a time, so a bad write is easy to trace.

## Each lecture

1. **List the source's scope.** Read the slides (or the book section in book
   mode) and list what they teach. That list is the ceiling. If the source isn't
   available, say so and limit the pass to formatting: a footer without slide
   numbers, no scope judgements.
2. **Judge every note** against that list as keep, reformat, rewrite, split or
   retire, with a one-line reason. Most notes in a decent deck are keep or
   reformat.
3. **Fill gaps** the slides teach and no card tests, as in any build. A textbook
   may finish a thin topic but not add a new one.
4. **Rebuild the backs** in the house style: one to three short lines, a figure
   where it helps, the source footer.
5. **Check the drafts** against the [card quality](card-quality.md) review
   points, and save them with `check_cards` for larger batches.
6. **Snapshot, write, read back** (below).
7. **Report** what was kept, reformatted, rewritten, split, retired and added,
   with source pages, and anything held for the student.

## Protect the history

- Edit in place. Keep cloze numbers and their answers where the question stays
  the same; reformatting around a blank does not change what it asks.
- A split keeps the original note for the part closest to its old question and
  adds new notes for the rest.
- When a studied card's question would change (a different answer, a removed or
  re-aimed blank), list it for the student with the current and proposed text
  before writing it. Nothing on that list is written until they answer. New
  cards and cards never studied don't need this.
- Retire by suspending and tagging (for example `<tag root>::refactor::retired`),
  never by deleting. Cards beyond the source's ceiling are retired this way, and
  the student can bring any back.
- Tag every changed or added note (for example `<tag root>::refactor::<date>`),
  so the refactor can be found, reviewed or undone.
- Leave image-occlusion notes, scheduling, decks and suspension of untouched
  cards alone unless the task is about them.

## Snapshot and readback

Before a lecture's first write, fetch the notes' current fields, tags and card
states with the Anki MCP and keep them as the "before": `save_snapshot` stores
the `notes_info` output (full fields, not excerpts) and the `cards_stats`
records in the workspace. That copy is what makes the edits reversible. After
writing, fetch the same notes again and compare: every cloze answer that was
meant to stay is unchanged, no cloze number was lost, each note's card count
matches its cloze numbers, the tags are there, every image the backs reference
exists in the collection's media, and no card's review count went down. Fix or
report each difference before moving to the next lecture. `compare_readback`
does this comparison from the readback, the card stats and the media list, and
takes the note IDs whose question change the student approved. Read the collection
through the Anki MCP only; never open Anki's database file directly.

## Finding what's left

Source tags or lecture decks usually group notes by lecture. To pick up a
refactor across sessions, list the lectures with no refactor tag yet and let the
student choose the order (newest lectures first is a good default). Keep the
decision record per lecture so a later "adjust L004" starts from it.
