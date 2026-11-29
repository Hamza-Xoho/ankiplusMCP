"""The book map: headings, printed page numbers, figure captions, chapters."""
from __future__ import annotations

import math
import re
from collections import Counter

import pymupdf

_HEADING_RATIO = 1.2
_RUNNING_SHARE = 0.3
_MIN_RUNNING_PAGES = 10
_SAMPLE_PAGES = 60
# 1-4 digits, which some text layers split with single spaces ("1 050", "1 1 46", "1 04").
_DIGIT_LINE = re.compile(r"^\s*(\d(?: ?\d){0,3})\s*$")
_CAPTION = re.compile(r"^(?:Fig(?:ure)?\.?)\s*(\d+[.\-–]\d+[A-Za-z]?)\s*(.*)", re.IGNORECASE)
_CHUNK = 50
_MAX_SPAN = 120
_MAX_BRIDGE = 10
_DICT_FLAGS = pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES


_WORD3 = re.compile(r"[^\W\d_]{3,}")
_PUNCT_RUN = re.compile(r"(?:[^\w\s]|_){3,}")
_LEADER = re.compile(r"^[\s.·…_\-]{3,}")
_MIN_LETTER_SHARE = 0.6
# Latin Extended-A/B and IPA letters: in an English textbook heading these are figure-label noise.
_ODD_LETTERS = re.compile(r"[\u0100-\u02af]")
_ODD_PUNCT = re.compile(r"[{}\\]")
# A line repeated on this many pages inside any window this wide is a running header.
_RUNNING_WINDOW = 12
_RUNNING_HITS = 4


def clean_title(text: str) -> str:
    """Collapse every run of whitespace (\r and \n included) to one space."""
    return " ".join(str(text).replace("\u00ad", "").split())


def _junk(title: str) -> bool:
    """Text-layer noise rather than a heading: too few letters, no real word, punctuation runs, dot leaders."""
    chars = [c for c in title if not c.isspace()]
    if not chars:
        return True
    letters = sum(1 for c in chars if c.isalpha())
    return (letters < _MIN_LETTER_SHARE * len(chars) or not _WORD3.search(title)
            or bool(_PUNCT_RUN.search(title)) or bool(_LEADER.match(title))
            or bool(_ODD_LETTERS.search(title)) or bool(_ODD_PUNCT.search(title)) or title[0].islower())


def _running_keys(cand: list[tuple[int, str, float]]) -> set[str]:
    """Lines that repeat on several pages close together: chapter running headers, even when the
    chapter is a small share of the book."""
    pages: dict[str, list[int]] = {}
    for n, text, _ in cand:
        pages.setdefault(_key(text), []).append(n)
    running = set()
    for k, ns in pages.items():
        ns = sorted(set(ns))
        if any(ns[i + _RUNNING_HITS - 1] - ns[i] < _RUNNING_WINDOW for i in range(len(ns) - _RUNNING_HITS + 1)):
            running.add(k)
    return running


def _key(text: str) -> str:
    return re.sub(r"\d+", "", text).strip().lower()


def _all_caps(title: str) -> bool:
    letters = [c for c in title if c.isalpha()]
    return len(letters) >= 2 and all(c.isupper() for c in letters)


def _with_ends(items: list[dict], page_count: int) -> list[dict]:
    for i, h in enumerate(items):
        end = page_count
        for nxt in items[i + 1:]:
            if nxt["level"] <= h["level"]:
                end = nxt["pdf_page"] - 1
                break
        h["end_page"] = max(h["pdf_page"], end)
    return items


def _heading(level: int, title: str, page: int, source: str) -> dict:
    return {"id": "", "level": level, "title": title, "pdf_page": page, "end_page": page, "source": source}


def _finish(items: list[dict], page_count: int) -> list[dict]:
    _with_ends(items, page_count)
    for i, h in enumerate(items):
        h["id"] = f"h{i}"
    return items


def bookmark_headings(doc) -> list[dict]:
    items = []
    for entry in doc.get_toc(simple=True):
        level, title, page = entry[0], clean_title(entry[1]), entry[2]
        if not isinstance(page, int) or page < 1 or page > doc.page_count or not title:
            continue
        items.append(_heading(max(1, level), title, page, "bookmark"))
    return _finish(items, doc.page_count)


def detect_headings(doc, pages: range, texts: dict[int, str] | None = None) -> list[dict]:
    """Font-size headings over `pages` (1-based). One get_text('dict') per page."""
    sizes: Counter = Counter()
    per_page: dict[int, list[tuple[str, float]]] = {}
    for n in pages:
        if n < 1 or n > doc.page_count:
            continue
        if texts is not None and not (texts.get(n) or "").strip():
            continue
        lines = []
        for block in doc[n - 1].get_text("dict", flags=_DICT_FLAGS).get("blocks", []):
            for line in block.get("lines", []):
                spans = [s for s in line.get("spans", []) if s.get("text", "").strip()]
                if not spans:
                    continue
                for s in spans:
                    sizes[round(s["size"] * 2) / 2] += len(s["text"].strip())
                lines.append((clean_title("".join(s["text"] for s in spans)), max(s["size"] for s in spans)))
        per_page[n] = lines
    if not sizes:
        return []
    body = sizes.most_common(1)[0][0]
    cand: list[tuple[int, str, float]] = []
    for n, lines in per_page.items():
        for text, size in lines:
            if size >= _HEADING_RATIO * body and 3 <= len(text) <= 90 and not _junk(text):
                cand.append((n, text, round(size * 2) / 2))
    if not cand:
        return []
    if len(per_page) >= _MIN_RUNNING_PAGES:
        keys = sorted(per_page)
        step = max(1, len(keys) // _SAMPLE_PAGES)
        sample = set(keys[::step])
        seen: dict[str, set[int]] = {}
        for n, text, _ in cand:
            if n in sample:
                seen.setdefault(_key(text), set()).add(n)
        running = {k for k, v in seen.items() if len(v) / len(sample) >= _RUNNING_SHARE}
    else:
        running = set()
    running |= _running_keys(cand)
    cand = [c for c in cand if _key(c[1]) not in running]
    # Sizes are already rounded to 0.5 pt. At the same size an ALL-CAPS line is the more major heading
    # (PHARYNX above "Skeletal framework"). At most 3 detected levels.
    keyed = [(n, t, (s, _all_caps(t))) for n, t, s in cand]
    ranked = sorted({k for _, _, k in keyed}, key=lambda k: (-k[0], not k[1]))
    # Merge from the top, not the bottom: the smallest (most used) ranks stay distinct, so with larger
    # chapter/part sizes above them PHARYNX and "Skeletal framework" still get different levels.
    level_of = {k: max(1, 3 - (len(ranked) - 1 - i)) if len(ranked) > 3 else i + 1
                for i, k in enumerate(ranked)}
    out = [_heading(level_of[k], t, n, "detected") for n, t, k in sorted(keyed, key=lambda c: c[0])]
    return _finish(out, doc.page_count)


def sparse(doc, toc) -> bool:
    return len(toc) < doc.page_count / 20


def build_headings(doc) -> list[dict]:
    marks = bookmark_headings(doc)
    if not sparse(doc, doc.get_toc(simple=True)):
        return marks
    detected = detect_headings(doc, range(1, doc.page_count + 1))
    marked = {(m["title"].lower(), m["pdf_page"]) for m in marks}
    merged = list(marks)
    for d in detected:
        if (d["title"].lower(), d["pdf_page"]) in marked:
            continue
        parent = 0
        for m in marks:
            if m["pdf_page"] <= d["pdf_page"]:
                parent = m["level"]
        merged.append(_heading(parent + d["level"], d["title"], d["pdf_page"], "detected"))
    merged.sort(key=lambda h: (h["pdf_page"], h["source"] != "bookmark"))
    return _finish(merged, doc.page_count)


def _page_offsets(doc) -> dict[int, list[int]]:
    cands: dict[int, list[int]] = {}
    for n in range(1, doc.page_count + 1):
        page = doc[n - 1]
        h = page.rect.height
        for b in page.get_text("blocks"):
            if b[1] > 0.1 * h and b[3] < 0.9 * h:
                continue
            for line in str(b[4]).splitlines():
                m = _DIGIT_LINE.match(line)
                if m and n - int(m.group(1).replace(" ", "")) >= 0:
                    cands.setdefault(n, []).append(n - int(m.group(1).replace(" ", "")))
    return cands


def page_map(doc) -> list[dict]:
    per_page: dict[int, int] = {}
    for n in range(1, doc.page_count + 1):
        label = doc[n - 1].get_label()
        if label and label.isascii() and label.isdigit() and int(label) >= 1:
            per_page[n] = n - int(label)
    if not per_page:
        cands = _page_offsets(doc)
        support = Counter(o for offs in cands.values() for o in set(offs))
        confirmed = {o for o, c in support.items() if c >= 3}
        for n, offs in cands.items():
            ok = [o for o in offs if o in confirmed]
            if ok:
                per_page[n] = max(ok, key=lambda o: support[o])
    ranges: list[dict] = []
    for n in sorted(per_page):
        off = per_page[n]
        last = ranges[-1] if ranges else None
        if last and last["offset"] == off and n - last["pdf_end"] - 1 <= _MAX_BRIDGE:
            last["pdf_end"] = n
        else:
            ranges.append({"pdf_start": n, "pdf_end": n, "offset": off})
    return ranges


def printed_page(pmap: list[dict], pdf_page: int) -> int | None:
    for r in pmap:
        if r["pdf_start"] <= pdf_page <= r["pdf_end"]:
            return pdf_page - r["offset"]
    return None


def pdf_page_for(pmap: list[dict], printed: int) -> int | None:
    for r in pmap:
        pdf = printed + r["offset"]
        if r["pdf_start"] <= pdf <= r["pdf_end"]:
            return pdf
    return None


def captions(doc, texts: dict[int, str]) -> list[dict]:
    out: list[dict] = []
    seen: set[str] = set()
    for n in sorted(texts):
        for line in (texts[n] or "").splitlines():
            m = _CAPTION.match(line.strip())
            if m and m.group(1) not in seen:
                seen.add(m.group(1))
                out.append({"label": m.group(1), "text": m.group(2).lstrip(" .:–-").strip()[:200], "pdf_page": n})
    return out


def _chunks(start: int, end: int) -> list[tuple[int, int]]:
    total = end - start + 1
    k = max(1, math.ceil(total / _CHUNK))
    base, extra = divmod(total, k)
    out, a = [], start
    for i in range(k):
        b = a + base + (1 if i < extra else 0) - 1
        out.append((a, b))
        a = b + 1
    return out


def chapters(headings: list[dict], page_count: int) -> list[dict]:
    if page_count < 1:
        return []
    tops = [h for h in headings if h["level"] == 1]
    spans: list[tuple[str | None, int, int]] = []
    if not tops:
        spans = [(None, 1, page_count)]
    else:
        if tops[0]["pdf_page"] > 1:
            spans.append(("Front matter", 1, tops[0]["pdf_page"] - 1))
        spans += [(h["title"], h["pdf_page"], h["end_page"]) for h in tops]
    out: list[dict] = []
    for title, a, b in spans:
        if title is not None and b - a + 1 <= _MAX_SPAN:
            out.append({"title": title, "pdf_start": a, "pdf_end": b})
            continue
        for s, e in _chunks(a, b):
            label = f"Pages {s}–{e}" if title is None else f"{title} (pages {s}–{e})"
            out.append({"title": label, "pdf_start": s, "pdf_end": e})
    return [{"n": i + 1, **c} for i, c in enumerate(out)]
