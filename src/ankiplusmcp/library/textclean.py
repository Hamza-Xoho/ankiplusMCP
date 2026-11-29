"""Page text extraction, text-layer quality check and letter-spacing repair."""
from __future__ import annotations

import re

_WORD = re.compile(r"[^\W\d_]+")
_NUMBER_LINE = re.compile(r"^\s*\d(?: ?\d){0,3}\s*$")  # also "1 050", as in pdfmap._DIGIT_LINE
_GAP_FACTOR = 0.25
_SPACED_LIMIT = 0.25
_MIN_CHARS = 40
# A soft hyphen (U+00AD) marks a possible break inside a word; with the line break after it, it joins.
_SOFT_HYPHEN = re.compile("\u00ad[ \t]*(?:\r?\n[ \t]*)?")


def drop_soft_hyphens(text: str) -> str:
    return _SOFT_HYPHEN.sub("", text) if "\u00ad" in text else text


def spaced_ratio(text: str) -> float:
    """Share of single-letter alphabetic tokens (other than a, A, I) among
    alphabetic tokens. Normal prose has almost none; letter-spaced layers many."""
    tokens = _WORD.findall(text)
    if not tokens:
        return 0.0
    return sum(1 for t in tokens if len(t) == 1 and t not in "aAI") / len(tokens)


def quality(text: str) -> str:
    if len("".join(text.split())) < _MIN_CHARS:
        return "none"
    return "spaced" if spaced_ratio(text) > _SPACED_LIMIT else "good"


def resegment_page(page) -> str:
    """Rebuild text from character boxes (the ClearScan repair).

    Whitespace characters in the layer are ignored. A space is inserted only
    where the horizontal gap between consecutive visible characters on a line
    exceeds 0.25 x font size; each line ends with a newline.
    """
    lines: list[str] = []
    for block in page.get_text("rawdict", sort=True).get("blocks", []):
        for line in block.get("lines", []):
            out: list[str] = []
            prev_x1 = None
            for span in line.get("spans", []):
                size = span.get("size") or 10.0
                for ch in span.get("chars", []):
                    if not ch["c"].strip():
                        continue
                    x0, _, x1, _ = ch["bbox"]
                    if prev_x1 is not None and x0 - prev_x1 > _GAP_FACTOR * size:
                        out.append(" ")
                    out.append(ch["c"])
                    prev_x1 = x1
            if out:
                lines.append("".join(out))
    return "\n".join(lines)


def page_text(page) -> tuple[str, str]:
    text = drop_soft_hyphens(page.get_text("text"))
    q = quality(text)
    if q == "none":
        return "", "none"
    if q == "spaced":
        fixed = drop_soft_hyphens(resegment_page(page))
        if quality(fixed) == "good":
            return fixed, "repaired"
    return text, "layer"


def strip_page_number_lines(text: str) -> str:
    return "\n".join(l for l in text.split("\n") if not _NUMBER_LINE.match(l)) if text else text
