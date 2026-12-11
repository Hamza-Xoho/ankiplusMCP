# Diagram cards

Use image occlusion when the learning requirement includes identifying a structure
in an image or locating a labelled feature. A relevant image may instead belong
on a textual card's back. Clinical images and decorative figures do not
necessarily need masks.

If the user's collection already has image-occlusion notes for the course (check
the tag list or existing notes), their labelled anatomy and histology figures are
expected to get occlusion notes too, unless there is a reason not to; give that
reason in the report.

For a lecture, inspect the figure inventory once and choose figures by uncovered
learning requirements. A finished extraction lists its occlusion candidates,
ranked, with logos, title banners, text slides and repeated figures left out;
start there, but the ranking only counts clean labels and does not judge teaching
value. Prefer a representative view over repeated versions; do
not select only the cleanest figure if another tests the needed structure.
Record meaningful skipped figures with a short reason. Scope this to the user's
requested material; a one-diagram task needs no lecture-wide figure survey.

Choose the image to occlude by what the exam will show. For anatomy that is
usually a textbook figure the lecturer put on the slides (Gray's, Netter, Grant's
and the like), or the book's own version of it from the student's library, rather
than a hand-drawn sketch or a handout diagram. Histology wants the micrograph the
slides use. Work from the figure at its native resolution (the image embedded in
the slide, not a screenshot of the slide), cropped to the figure, so labels stay
sharp on a phone (`export_figures` with `native: true`, or `get_book_figure`).

Inspect the actual image before placing masks. OCR proposes labels/rectangles;
it is not proof that every label was detected or correctly read. Use page renders
for garbled extraction and adjust masks manually where needed.

Each tested group should hide the intended answer completely without obscuring
the anatomy needed to identify it. Repeated labels for the same target may need
the same group so another copy does not reveal the answer. Check titles, legends,
leader lines and neighbouring text for leakage. Preserve useful orientation and
visual landmarks.

Inspect each distinct generated question and its answer view, including grouping
and mask boundaries. A single outline preview does not prove that every hidden
state works. If a target cannot be identified reliably from the image, leave that
card unresolved or choose another view.

AnkiPlus's occlusion builder returns fields and media; save the intended note
explicitly. Follow the installed tool schema and actual note-type requirements.
Store media and write notes only within the user's authorization. Verify that
media resolves and generated card groups match the inspected questions. Report
note counts separately from generated card counts.
