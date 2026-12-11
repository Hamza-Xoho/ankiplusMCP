# Authoring and repairing cards

## Decide what earns retrieval practice

Target the knowledge the learner must retrieve for the requested learning goal.
Preserve examinable source detail without making every aside a card. A useful
mechanism can be tested as a short causal relationship; long explanations belong
on the back or in study notes. Being derivable does not automatically make a fact
unworthy of practice: consider the need for fast, reliable recall.

Identify gaps against selected existing cards first. An extra lecture detail gets
its own focused retrieval target; sufficient visible context may repeat without
retesting the existing fact. Zero new cards is a valid outcome.

## The source sets the ceiling

For a lecture build the slides are the limit of what a card may ask: list the
learning objectives and examinable content from the slides first and treat that
list as the scope. A textbook may finish a topic the slides cover thinly (the
missing half of a pair, the definition a slide assumes) but does not add a topic
the slides don't teach; those go to the report as suggestions, not to the deck.
When slides and a book disagree, follow the student's saved conflict rule (by
default the slides win the front) and put one short warning line on the back
only when it changes the answer. In book mode the book section is the ceiling
instead. Cards already in the deck that go beyond the ceiling are suspended and
tagged, not deleted ([refactoring a deck](refactoring-a-deck.md)).

## Write questions that work independently

Prefer cloze for concise textual relationships, Basic for questions that are
clearer as direct prompts, and image occlusion for visual identification. Match
available note types and fields; preserve shared types and templates.

- Test a focused relationship or answer unit. Split independent facts and
  unstructured lists. Named phrases, ranges and necessary units can form one
  answer; punctuation alone does not determine atomicity.
- Leave enough context that a knowledgeable learner can answer at the intended
  level. Use category hints only when they clarify scope without supplying the
  answer. Keep necessary conditions visible.
- Check every generated cloze card separately. Visible siblings, sentence
  grammar, titles and hints can reveal an answer, including through a shared word
  stem (a visible "thyropharyngeus" gives away a hidden "thyroid"). One good
  deletion is sufficient; adding a deletion must add worthwhile retrieval practice.
- Test reverse directions only when useful and sufficiently specific. A category
  can have several valid members. Clozing both sides does not fix ambiguity.
- For a genuine sequence, supply the order/context needed to distinguish steps.
  Sequential reveal belongs to ordered recall, not arbitrary collections.
- Preserve the source's terminology, scope, hedges and units. Separate any
  requested outside explanation from lecture-supported facts and cite its source.
  Surface suspected errors instead of silently repeating or correcting them.
- Write new cards consistently with the existing cards activated alongside them.
  If the lecture states a generalisation that an activated AnKing card contradicts
  or qualifies, don't let the new front teach it unqualified: word it to the
  lecture's scope, put the disagreement on the back, and list it in the report.

## Worked example: reverse ambiguity

Synthetic source p6: Within the lecture's examples, devices Alpha and Beta both
implement protocol P. The objective is to identify each device's protocol.

Weak: `{{c2::Device Alpha}} implements protocol {{c1::P}}`

The c2 question has at least two valid answers under the source. Better:

- `<b>Device Alpha</b> implements protocol {{c1::P}}` — p6
- `<b>Device Beta</b> implements protocol {{c1::P}}` — p6

Keep the lecture's restricted scope in visible text where needed to avoid a
broader claim. The example tests the requested direction without generating
ambiguous reverse cards. This is an illustration, not an Anki payload schema.

## Make the back useful

The front must be answerable before the back appears. The back is where
understanding lives, and it is read in a few seconds mid-review, so it has to
work at a glance. Shared decks such as AnKing show the shape: one to three short
bullets, each doing one job, often with a picture carrying most of the context.
Useful jobs, roughly in order of value:
- the why: the mechanism or what the name means, in one line;
- a real case or clinical consequence that makes the fact matter;
- the contrast with the thing it is most often confused with, or a mnemonic;
- a figure: a labelled diagram, scan or clinical photo, ideally the textbook's own.

A textbook or other reference is a source for this context and for figures, not
material to summarise onto the card. Pick the one or two things that help, and
leave the rest out. Put the source in a short, quiet footer line rather than in
the text ("Gray's says..." and page numbers mid-sentence make a back slower to
read). Keep source disagreements and long reasoning in the build report; the
card gets one short warning line only when the disagreement changes the answer.
[Reviewing cards](reviewing-existing-cards.md) has more on writing Extras. Neither
a fixed line limit nor an image on every card improves quality by itself.

Tier labels can express importance; no tier percentage is required. Generate
peripheral cards suspended only when that preparation is requested; do not create
extra notes just to fill a tier.

## The AnKing look

Students reviewing hundreds of cards a day read the AnKing/AnkiHub Step decks
fastest, so new and refactored cards follow their shape unless the student's own
conventions say otherwise. Formatting polish still comes after correct recall.

- **Front:** one short sentence, usually one blank and rarely more than two.
  Bold the subject (the structure, drug or process the card is about), underline
  the qualifier that changes the meaning (*unilateral*, *arises*, *inserts*,
  *except*), and italicise an action word when the blank is the action. Keep
  emphasis sparing: a front where half the words are bold has no emphasis.
- **Extra:** one to three short lines, each doing one job, or just a figure
  when the figure says it better. No "the slides say" or "Gray's says" in the
  text.
- **Source footer:** the last thing in Extra, small and plain, so the source is
  there without being read every review: lecture title and slides, then any
  book and printed page, for example
  `<div class="src">Soft Palate and Tonsils, slide 8 · Gray's 3e p. 1106</div>`.
  The `src` class is styled by the AnkiPlus note type; on other note types it
  still reads as a plain last line.
- **Figures:** an `<img>` in Extra, sized by the note type, ahead of the footer.
- Format chemistry, units and formulas correctly, and keep a formula from
  breaking across lines (`<span class="nw">…</span>` on the AnkiPlus note type).

Field names differ between note types (Extra, Back Extra, Back): check the target
note type's fields before writing, and put this content where that note type
shows it on the back.

## Images on the back

Look for a figure for every card and use one where it does real work: a labelled
diagram of the structure, the histology slide, the curve the mechanism produces,
a clinical photo or scan. Take it from the lecture slides first (the lecturer
chose it, and it is what the exam shows), then from the student's textbooks
([textbook library](textbook-library.md)). Skip it where a picture adds nothing,
such as a definition or a number. One figure can serve several cards about the
same structure. Store each image once under a stable, descriptive name (course,
discipline, subject: `med231_an_tensor_veli_palatini.jpg`), small enough to sit
in about half a phone screen, and re-use it rather than storing copies.
`export_figures` with `native: true` pulls a slide's embedded figure at its own
resolution, `get_book_figure` a textbook's, and `prepare_media` crops, sizes and
names either for the back. `check_cards` with `look: true` flags fronts and
backs that drift from this shape; judge each warning rather than obeying it.

## Review with a stopping condition

For each new or changed card, check:
1. The question has an appropriate, unambiguous answer using visible context.
2. The cited source supports the claim, including its qualifications.
3. The deletion tests useful knowledge without accidental answer leakage.
4. The back explains without becoming necessary to interpret the question.

Across the selected and new cards, check duplicate retrieval targets, confusing
near-twins, consistent terms and units, and coverage of requested requirements.
Make discriminating conditions visible or use a focused comparison. Inspect new
card renders when layout, clozes, media or templates could alter the question;
show requested previews. Mechanical checks cannot establish factual correctness.
For larger builds (a couple of dozen notes or more), saving the drafts with
`save_cards` and running `check_cards` before writing is a cheap way to catch
format errors, leaking siblings and list clozes across the whole batch. Its
warnings point at cards worth a second look; judge each one rather than obeying it.

Fix a specific defect, then recheck that card and affected neighbours. A blocker
still unresolved after two correction passes stays out of activation: report it
as unresolved rather than repeatedly restarting the batch. Independent review is
optional and should address a named uncertainty, not automatically summon panels.

For repairs, inspect siblings and near-twins first. Preserve review history;
resetting, deleting or suspending existing cards must fit the authorized task.
