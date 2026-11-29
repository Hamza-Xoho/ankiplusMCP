# Reviewing, improving and applying changes to existing cards

## Scope the review

Agree what's in scope before reading cards one by one: "my custom cards" usually
means the user's own notes, not shared decks (AnKing, AnkiHub-linked) and not
notes they have already retired or flagged. Read the user's tags and decks for
signals like that rather than guessing. For a large set, work deck by deck so
progress is resumable and the user can review in chunks.

Fetch only the fields you need, and fetch the note type's field names first so
you edit the right field (Extra, Back Extra, Back, etc. vary by note type).

## What to look for

**On the front (the question):**
- Is it correct? Check against the source where one exists, and against standard
  knowledge otherwise. A card that teaches an error is worse than no card.
- Is the answer unambiguous from what's visible? Would a knowledgeable learner
  know which answer is wanted?
- Does anything on the card give the answer away (siblings, grammar, a hint, a
  title, a term left visible that should be tested)?
- Is the terminology current? Outdated or stigmatising terms copied from a source
  can be updated, with the change noted.

**On the back (Extra):**
A good Extra turns a memorised fact into an understood one, which makes it easier
to retrieve and harder to confuse with neighbours. Useful material, roughly in
order of value:
- the mechanism: why this is true, in a sentence or two;
- what the name means (word roots often make anatomy and pharmacology terms
  self-explaining);
- why it matters: a clinical, practical or exam consequence;
- the contrast with the thing it's most often confused with;
- a mnemonic, if a good one exists;
- an orientation line for image cards (what view, which way is anterior).

Keep it short enough to read in a few seconds during review: a few short
bullets and a figure usually beat a paragraph. When a textbook is available, use
it to choose the most helpful context and figure, not to add every related fact. Build on what's
already there: keep the user's existing useful text, figures and source lines,
and add around them. A card whose Extra already does this job needs no change.

## Grade proposed changes by confidence

Not every finding deserves the same action. Sort them so the user can decide
quickly:
- **Fix**: clearly wrong or harmful as written (a factual error, a dangerous
  ambiguity). Say what's wrong and what the evidence is.
- **Improve**: correct but weak (a giveaway, a missing worthwhile cloze).
- **Check the source first**: the card disagrees with standard references but
  might faithfully reflect the lecture. The source wins for exam purposes; flag it
  for the user to verify rather than overwriting it.
- **Optional**: style and polish.

Enriching Extras is lower-risk than editing fronts, because the front is what the
learner is tested on and has review history attached.

## Edits that preserve history

- Edit in place. Replacing a note discards its review history.
- Keep existing cloze numbers. Adding a new number creates a new card, which is
  fine when it adds worthwhile retrieval, but say so in the proposal.
- Don't remove an existing cloze number unless the card is meant to go; its card
  is left empty, so offer to suspend it.
- Rewording a cloze so it tests a different fact keeps the number but not the
  meaning: the card's history now describes a question it no longer asks. Point
  this out rather than presenting it as history-preserving.
- Preserve media references (`<img src=...>`), source/citation lines and any
  structured HTML the note type relies on. Losing a figure silently is a common
  and annoying failure.
- Don't touch scheduling, deck, tags or suspension as a side effect of editing
  text.

## Presenting a review

Show the user before/after for each change, grouped so they can approve in bulk
("all Extras in Anatomy") and pick out exceptions. Lead with the front changes
and suspected errors, since those need their judgement most. A review page, a
table, or a structured file all work: pick what suits the size of the set and
where the user will read it.

If the changes will be applied by another session or tool, package them as exact
before/after text per note and field, with note IDs, the confidence grade, and the
rules the applier should follow. That makes execution checkable rather than a
second round of judgement.

## Applying a prepared change set

When the reasoning has been done elsewhere and the user hands over the edits,
your job is careful execution, not re-reviewing. Read any accompanying
instructions fully and confirm the counts (how many fronts, Extras, held items)
before writing.

For each note:
1. Fetch its current state.
2. Check that it still matches the "before" the change was written against. If it
   doesn't (the user edited it since, or the ID is wrong), skip it and report why
   rather than forcing the change.
3. Check the "after" keeps every media reference and source line the current field
   has.
4. Write, then re-read and confirm the field now equals the intended text.

Apply only what the user approved; items marked for checking or optional are held
and listed at the end with current vs proposed text. Work in batches (a deck at a
time) so a failure partway through is easy to locate and resume. Ask the user to
close any Anki editor or browser window showing these notes before you start,
since an open editor can overwrite the change.

Finish with applied / skipped / failed counts with note IDs and reasons, the held
items, and how many new cards were created by added clozes. Then remind the user
to sync.
