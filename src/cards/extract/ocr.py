"""Measured v1 OCR: threshold 128, upscale 2x, four PSM modes.

Two engines, chosen by `backend()`:
  ocria-nano  (default) LlamaIndex's OCRia-nano-1 via the `liteparse` package, a core
              dependency. Its ~72 MB model downloads on first use (or `ankiplusmcp setup`).
  tesseract   (fallback) the system `tesseract` program, four PSM passes. Used when
              liteparse cannot be imported, or when ANKIPLUSMCP_OCR_BACKEND=tesseract.
Both return the same word dicts, so every step after the engine is shared.
"""
from collections import defaultdict
import os

PSM_MODES = [11, 6, 12, 4]
CACHE_LIMIT = 2000


def _binarise(img, threshold=128, scale=2):
    from PIL import Image
    # A PIL lookup table yields exactly the v1 binary pixels without allocating
    # numpy's intermediate int64 array for every OCR-grade image.
    b = img.convert("L").point(lambda value: 0 if value < threshold else 255)
    if scale != 1:
        b = b.resize((b.width * scale, b.height * scale), Image.LANCZOS)
    return b


binarise = _binarise

BACKENDS = ('tesseract', 'ocria-nano')


def available(name):
    """Whether OCR engine `name` can run here (OCRia's model may still need its first download)."""
    if name == 'tesseract':
        import shutil
        return shutil.which('tesseract') is not None
    if name == 'ocria-nano':
        import importlib.util
        return importlib.util.find_spec('liteparse') is not None
    raise ValueError(name)


def backend():
    """ANKIPLUSMCP_OCR_BACKEND when set; else OCRia-nano when liteparse is installed, else Tesseract."""
    name = os.environ.get('ANKIPLUSMCP_OCR_BACKEND', '').strip().lower()
    if not name:
        if available('ocria-nano') or not available('tesseract'):
            return 'ocria-nano'
        return 'tesseract'
    if name not in BACKENDS:
        from ..common.errors import CardsError
        raise CardsError('E24', f'OCR: field ANKIPLUSMCP_OCR_BACKEND={name!r} unknown',
                         'set it to ocria-nano or tesseract, or unset it')
    return name


def _ocria_model():
    """The installed, complete OCRia-nano model package, or None."""
    from liteparse import models
    found = [m for m in models.list() if m.name.startswith('ocria-nano') and m.complete]
    return found[0] if found else None


def ensure_ocria_model(quiet=True):
    """Download the OCRia-nano model once (about 72 MB, into liteparse's user cache)."""
    from ..common.errors import CardsError
    try:
        if _ocria_model() is None:
            from liteparse import models
            models.pull('ocria-nano', quiet=quiet)
    except ImportError as exc:
        raise CardsError('E24', 'OCR: field liteparse not installed',
                         'reinstall ankiplusmcp, or set ANKIPLUSMCP_OCR_BACKEND=tesseract') from exc
    except Exception as exc:
        raise CardsError('E24', f'OCR: field ocria-nano model download failed: {exc}',
                         'connect to the internet once and retry, or run `ankiplusmcp setup`') from exc


_PARSER = []


def _ocria_parser():
    """One LiteParse instance per process (model load is the slow part)."""
    if not _PARSER:
        ensure_ocria_model()
        from liteparse import LiteParse
        _PARSER.append(LiteParse(ocr_backend='ocria-nano', output_format='json', emit_word_boxes=True,
                                 num_workers=1, quiet=True, ocr_failure_fatal=False))
    return _PARSER[0]


def _group_lines(words):
    """Give words on the same visual line one line_id, whatever text item OCRia put them in.

    OCRia often returns one phrase as several text items ("Slow membrane" | "depolarization.")
    and sometimes a whole paragraph as one. Regrouping its word boxes by geometry lets the
    shared merge_line_words / merge_stacked_lines rules decide labels, exactly as for Tesseract."""
    lines = []   # [top, bottom, words]
    for w in sorted(words, key=lambda w: (w["top"] + w["height"] / 2, w["left"])):
        top, bottom = w["top"], w["top"] + w["height"]
        for line in lines:
            overlap = min(bottom, line[1]) - max(top, line[0])
            if overlap >= 0.5 * min(w["height"], line[1] - line[0]):
                line[0], line[1] = min(top, line[0]), max(bottom, line[1])
                line[2].append(w)
                break
        else:
            lines.append([top, bottom, [w]])
    out = []
    for k, (_, _, ws) in enumerate(lines):
        for w in ws:
            out.append({**w, "line_id": (0, 0, k)})
    return out


def _ocria_words(im, min_conf, min_len):
    """OCRia-nano word boxes in `im` pixels, shaped like `_words` output (conf 0-100).

    The image is wrapped as a one-page PDF at 72 dpi, so LiteParse's 72-dpi viewport
    coordinates are exactly image pixels."""
    import io
    buffer = io.BytesIO()
    im.convert('RGB').save(buffer, format='PDF', resolution=72.0)
    parser = _ocria_parser()
    try:
        result = parser.parse(buffer.getvalue())
    except Exception as exc:
        from ..common.errors import CardsError
        raise CardsError('E24', f'OCR: field ocria-nano failed: {exc}',
                         'retry extraction, or set ANKIPLUSMCP_OCR_BACKEND=tesseract') from exc
    out = []
    page = result.pages[0] if result.pages else None
    if page is None:
        return out
    sx = im.width / page.width if page.width else 1.0
    sy = im.height / page.height if page.height else 1.0
    for item in page.text_items:
        conf = 100.0 * (item.confidence if item.confidence is not None else 1.0)
        if conf < min_conf:
            continue
        for w in (item.words or [item]):
            t = w.text.strip()
            if not t or len(t) < min_len:
                continue
            out.append({"text": t, "conf": conf,
                        "left": int(round(w.x * sx)), "top": int(round(w.y * sy)),
                        "width": int(round(w.width * sx)), "height": int(round(w.height * sy))})
    return _group_lines(out)


def page_words(image, min_conf=20, min_len=1):
    """All words of a whole scanned page (no label filtering), for pdf.py."""
    if backend() == 'ocria-nano':
        return _ocria_words(image, min_conf, min_len)
    return _words(_binarise(image), 6, min_conf, min_len)


def _words(im, psm, min_conf, min_len, encoded=None):
    import csv
    import io
    import os
    import subprocess
    if encoded is None:
        buffer = io.BytesIO()
        im.save(buffer, format='TIFF', compression='raw')
        encoded = buffer.getvalue()
    try:
        process = subprocess.run(
            ['tesseract', 'stdin', 'stdout', '--psm', str(psm), 'tsv'],
            input=encoded, capture_output=True, timeout=30,
            env={**os.environ, 'OMP_THREAD_LIMIT': '1'}, check=True)
    except (OSError, subprocess.SubprocessError) as exc:
        from ..common.errors import CardsError
        raise CardsError('E24', 'OCR: field tesseract unavailable or failed',
                         'install Tesseract with English data and retry extraction') from exc
    rows = list(csv.DictReader(io.StringIO(process.stdout.decode()), delimiter='\t'))
    d = {key: [row[key] for row in rows] for key in
         ('text','conf','left','top','width','height','block_num','par_num','line_num')}
    for key in ('left','top','width','height'):
        d[key] = [int(x) for x in d[key]]
    out = []
    for i, txt in enumerate(d["text"]):
        t = txt.strip()
        if not t or len(t) < min_len:
            continue
        try:
            conf = float(d["conf"][i])
        except (ValueError, TypeError):
            continue
        if conf < min_conf:
            continue
        out.append({"text": t, "conf": conf,
                    "left": d["left"][i], "top": d["top"][i],
                    "width": d["width"][i], "height": d["height"][i],
                    "line_id": (d["block_num"][i], d["par_num"][i], d["line_num"][i])})
    return out


def merge_line_words(words, gap_ratio=1.2):
    """Tesseract returns ONE BOX PER WORD: 'Frontal lobe' arrives as two boxes.
    Occluding them separately asks the learner to recall the word 'lobe'."""
    out, lines = [], defaultdict(list)
    for w in words:
        lines[w["line_id"]].append(w)
    for ws in lines.values():
        ws.sort(key=lambda w: w["left"])
        cur = None
        for w in ws:
            if cur is None:
                cur = dict(w); continue
            gap = w["left"] - (cur["left"] + cur["width"])
            if gap <= gap_ratio * max(cur["height"], w["height"]):
                right = max(cur["left"] + cur["width"], w["left"] + w["width"])
                bottom = max(cur["top"] + cur["height"], w["top"] + w["height"])
                cur["top"] = min(cur["top"], w["top"])
                cur["left"] = min(cur["left"], w["left"])
                cur["width"] = right - cur["left"]
                cur["height"] = bottom - cur["top"]
                cur["text"] += " " + w["text"]
                cur["conf"] = min(cur["conf"], w["conf"])
            else:
                out.append(cur); cur = dict(w)
        if cur is not None:
            out.append(cur)
    return out


def merge_stacked_lines(regions, gap_ratio=0.8, overlap_frac=0.45):
    """Merge vertically stacked lines of ONE multi-line label into a single region.

    Must run BEFORE grouping. Without it, a word shared by two different
    multi-line labels collides: "SMOOTH / ENDOPLASMIC / RETICULUM" and
    "ROUGH / ENDOPLASMIC / RETICULUM" both yield a bare "ENDOPLASMIC", which
    text-matching then merges into one cloze index - hiding a word in two
    unrelated labels at once.

    Gap and size are judged against the block's FIRST-LINE height (_lh), not its
    accumulated height. Measured against the accumulated height, the third line
    of a 3-line label looks half-sized and fails the test, leaving an orphan
    ("RETICULUM") that then collides in exactly the way this function exists to
    prevent.
    """
    regs = sorted(regions, key=lambda r: (r["top"], r["left"]))
    out = []
    for r in regs:
        placed = False
        for m in out:
            l1, r1 = m["left"], m["left"] + m["width"]
            l2, r2 = r["left"], r["left"] + r["width"]
            inter = min(r1, r2) - max(l1, l2)
            narrow = min(m["width"], r["width"]) or 1e-9
            lh = m["_lh"] or 1e-9
            vgap = r["top"] - (m["top"] + m["height"])
            same_size = 0.5 <= (r["height"] / lh) <= 2.0
            if (inter / narrow >= overlap_frac
                    and -0.5 * lh <= vgap <= gap_ratio * lh   # padded boxes of adjacent lines overlap
                    and same_size and continues(m["text"], r["text"])):
                bottom = max(m["top"] + m["height"], r["top"] + r["height"])
                right = max(r1, r2)
                m["left"] = min(l1, l2)
                m["top"] = min(m["top"], r["top"])
                m["width"] = right - m["left"]
                m["height"] = bottom - m["top"]
                m["text"] = m["text"] + " " + r["text"]
                m["conf"] = min(m["conf"], r["conf"])
                placed = True
                break
        if not placed:
            n = dict(r)
            n["_lh"] = r["height"]          # this block's single-line height
            out.append(n)
    for m in out:
        m.pop("_lh", None)
    return out


# A line ending in one of these words runs on into the next line of the same label.
_RUN_ON = {"of", "and", "the", "to", "from", "with", "for", "in", "or", "on", "into", "at", "by"}


def continues(above, below):
    """Whether line `below` continues the label ending with `above`, rather than starting a new one.

    A column of separate labels ("Sphenoid bone" / "Nasopharyngeal tonsil" /
    "Tubal elevation") is stacked exactly like one multi-line label, and merging
    it would hide every structure in the column behind one mask. A new label
    starts with a capital letter; a continuation starts in lower case or with
    punctuation ("(CN IX)"), or follows a line that plainly runs on ("Pharyngeal
    branch of" / "[IX]"). ALL-CAPS labels ("SMOOTH" / "ENDOPLASMIC" /
    "RETICULUM") carry no case signal, so they keep stacking."""
    first = below.lstrip(" •·▪*–-")[:1]
    if not first.isalpha() or first.islower():
        return True
    words = above.split()
    if words and (words[-1].lower() in _RUN_ON or above.rstrip().endswith(("-", ",", "/"))):
        return True
    # "Sublingual" / "Gland": a lone head noun finishes the label above unless that label already has one.
    tail = below.split()
    if (len(tail) == 1 and _norm(tail[0]) in _HEAD_NOUNS and words
            and _norm(words[-1]) not in _HEAD_NOUNS):
        return True
    return above.isupper() and below.isupper()


# Nouns that end an anatomical name; alone on a line they belong to the label above.
_HEAD_NOUNS = {"gland", "glands", "duct", "ducts", "nerve", "nerves", "artery", "arteries", "vein", "veins",
               "muscle", "muscles", "ligament", "bone", "tonsil", "fold", "cell", "cells", "process",
               "cartilage", "fossa", "tubercle", "recess", "sinus", "membrane", "tissue", "lobe", "node",
               "nodes", "plexus", "ganglion", "canal", "tube", "fascia", "a", "n", "v", "m"}


def join_row_fragments(regions, gap_ratio=2.5):
    """Re-attach a lower-case fragment to the region just left of it on the same row.

    OCR sometimes returns "Stylohyoid" and "ligament" as two regions on one line.
    Left alone, stacking would hang "ligament" under the label above it, mixing
    two labels ("Styloid process ligament")."""
    out = [dict(r) for r in sorted(regions, key=lambda r: (r["left"], r["top"]))]
    joined = True
    while joined:
        joined = False
        for r in out:
            if not r["text"].lstrip()[:1].islower():
                continue
            for m in out:
                if m is r:
                    continue
                overlap = min(m["top"] + m["height"], r["top"] + r["height"]) - max(m["top"], r["top"])
                gap = r["left"] - (m["left"] + m["width"])
                if (overlap >= 0.5 * min(m["height"], r["height"])
                        and -0.5 * r["height"] <= gap <= gap_ratio * max(m["height"], r["height"])):
                    right = max(m["left"] + m["width"], r["left"] + r["width"])
                    bottom = max(m["top"] + m["height"], r["top"] + r["height"])
                    m["top"] = min(m["top"], r["top"])
                    m["width"], m["height"] = right - m["left"], bottom - m["top"]
                    m["text"] += " " + r["text"]
                    m["conf"] = min(m["conf"], r["conf"])
                    out.remove(r)
                    joined = True
                    break
            if joined:
                break
    return out


def garbled(text):
    """True when a word's letter case flips inside it the way OCR misreads stylised titles.

    Real labels are lower, Title or UPPER case words, plus short abbreviations
    (mRNA, IgA). Words such as "pOSteTTOT", "TIee" or "VIewS" are misreads."""
    import re
    if any(not (len(w) <= 4 or w.islower() or w.isupper() or w.istitle())
           for w in re.findall(r"[A-Za-z]+", text)):
        return True
    # Latin letters mixed with another script inside one word ("TபԻนlar") are a misread.
    for word in re.findall(r"[^\W\d_]+", text):
        if re.search(r"[A-Za-z]", word) and any(ord(c) > 0x24F for c in word):
            return True
    return False


GARBLED_BELOW = 90   # a case-scrambled region under this confidence is dropped, not offered as a label


def _norm(t):
    return t.lower().strip(" .,:;()")


# Junk OCR routinely invents from arrowheads, rules and citation lines.
_JUNK_EXACT = {"vv", "ww", "ay", "pr", "en", "ee", "te", "ae", "wide", "nam"}


def _is_junk(text, region_top):
    """Reject arrowhead artifacts, source URLs and figure credits."""
    t = text.strip()
    low = t.lower()
    if _norm(t) in _JUNK_EXACT:
        return True
    # URLs / citation lines, usually along the bottom edge
    if any(m in low for m in ("http", "www.", ".com", ".org", "/units", "://", "copyright", "©")):
        return True
    if region_top > 0.93 and (len(t) > 14 or "/" in t):
        return True
    # mostly non-alphabetic => not a label
    alpha = sum(c.isalpha() for c in t)
    if alpha < max(2, len(t) * 0.5):
        return True
    # repeated single character ("VVV", "III")
    if len(set(low.replace(" ", ""))) == 1:
        return True
    return False


def _looks_like_label(r):
    """Real figure labels are words, not fragments.

    Measured on two real slide figures: genuine labels came back at confidence
    85-96, while arrowhead/line artifacts came back as 2-3 character fragments
    at confidence 20-66. Short low-confidence fragments are therefore dropped;
    anything >=4 chars is kept for the human to judge from the preview.
    """
    t = r["text"].strip()
    alpha = "".join(c for c in t if c.isalpha())
    # Fragments: 1-3 letters are artifacts unless OCR is very sure.
    if len(alpha) <= 3 and r["conf"] < 75:
        return False
    # A 4+ letter run is word-shaped; keep it even at low confidence and let the
    # preview decide. ('Right' came back at conf 25 on a real figure and is a
    # genuine label - dropping it silently is the failure mode that matters.)
    return len(alpha) >= 4


def extract(path, min_conf=20, min_len=2, pad=0.004, group=True):
    from PIL import Image
    img = Image.open(path)
    W, H = img.size
    binim = _binarise(img)
    SW, SH = binim.size

    import io
    buffer = io.BytesIO()
    binim.save(buffer, format="TIFF", compression="raw")
    encoded = buffer.getvalue()
    best, best_score, best_psm = [], -1, None
    if backend() == 'ocria-nano':
        # One neural pass on the original colour image, boxes scaled to the binarised size
        # so the shared filters below see the same geometry as with Tesseract.
        ws = _ocria_words(img, min_conf, min_len)
        fx, fy = SW / W, SH / H
        for w in ws:
            w["left"] = int(w["left"] * fx); w["top"] = int(w["top"] * fy)
            w["width"] = int(w["width"] * fx); w["height"] = int(w["height"] * fy)
        best = [m for m in merge_line_words(ws) if any(c.isalpha() for c in m["text"])]
        best_psm = 'ocria-nano'
    for psm in (PSM_MODES if best_psm is None else ()):
        ws = _words(binim, psm, min_conf, min_len, encoded)
        merged = merge_line_words(ws)
        # score: prefer more distinct alphabetic labels, then higher mean conf
        alpha = [m for m in merged if any(c.isalpha() for c in m["text"])]
        score = (len(alpha), sum(m["conf"] for m in alpha) / max(len(alpha), 1))
        if score > (best_score if isinstance(best_score, tuple) else (-1, 0)):
            best_score, best, best_psm = score, alpha, psm

    regions = []
    for m in best:
        if _is_junk(m["text"], m["top"] / SH):
            continue
        regions.append({
            "text": m["text"],
            "conf": round(m["conf"], 1),
            "left":   round(max(0.0, m["left"] / SW - pad), 4),
            "top":    round(max(0.0, m["top"] / SH - pad), 4),
            "width":  round(min(1.0, m["width"] / SW + 2 * pad), 4),
            "height": round(min(1.0, m["height"] / SH + 2 * pad), 4),
        })
    regions = [r for r in regions if _looks_like_label(r)
               and not (r["conf"] < GARBLED_BELOW and garbled(r["text"]))]
    regions = merge_stacked_lines(join_row_fragments(regions))
    regions.sort(key=lambda r: (r["top"], r["left"]))

    # group repeated labels so every instance shares one cloze index
    repeated = {}
    if group:
        by_text = defaultdict(list)
        for r in regions:
            by_text[_norm(r["text"])].append(r)
        gid = 0
        for r in regions:
            r["_key"] = _norm(r["text"])
        seen = {}
        for r in regions:
            k = r["_key"]
            if k not in seen:
                gid += 1; seen[k] = gid
            r["group"] = seen[k]
            r.pop("_key")
        repeated = {k: len(v) for k, v in by_text.items() if len(v) > 1}
    else:
        for i, r in enumerate(regions, 1):
            r["group"] = i

    low = [r["text"] for r in regions if r["conf"] < 50]
    return {
        "width": W, "height": H,
        "psm_used": best_psm,
        "regions": regions,
        "repeated": repeated,
        "low_confidence": low,
        "note": ("OCR assists with coordinates; it does not decide what exists. "
                 "ALWAYS open the preview and compare against the figure before "
                 "authoring. Add any label OCR missed by estimating its rect."),
    }



words = _words

_VERSION = []


def tesseract_version():
    """First line of `tesseract --version`, cached for the process; 'unknown' if it cannot run."""
    if not _VERSION:
        import subprocess
        try:
            run = subprocess.run(['tesseract', '--version'], capture_output=True, timeout=30, check=True)
            text = (run.stdout or run.stderr).decode(errors='replace').strip()
            _VERSION.append(text.splitlines()[0] if text else 'unknown')
        except (OSError, subprocess.SubprocessError):
            _VERSION.append('unknown')
    return _VERSION[0]


_DIGEST = []


def code_digest():
    """SHA-256 hex of this file's bytes (cached for the process): any OCR code change changes the cache key."""
    if not _DIGEST:
        import hashlib
        from pathlib import Path
        _DIGEST.append(hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    return _DIGEST[0]


def engine_version():
    """Version string of the active OCR engine; 'unknown' when it cannot be determined."""
    if backend() == 'ocria-nano':
        try:
            found = _ocria_model()
            return f'ocria-nano {found.version}' if found else 'unknown'
        except Exception:
            return 'unknown'
    return tesseract_version()


def _cache_key():
    import hashlib
    return hashlib.sha256(repr((backend(), engine_version(), code_digest())).encode()).hexdigest()[:16]


def cached_extract(path, cache_dir):
    """`extract(path)`, remembered in `cache_dir` by image content and OCR settings."""
    if cache_dir is None or engine_version() == 'unknown':
        return extract(path)
    import hashlib
    import json
    from pathlib import Path
    from ..common.files import atomic_write
    cache_dir = Path(cache_dir)
    entry = cache_dir / f'{hashlib.sha256(Path(path).read_bytes()).hexdigest()}.{_cache_key()}.json'
    try:
        cached = json.loads(entry.read_text(encoding='utf-8'))
        if isinstance(cached, dict) and 'regions' in cached and 'repeated' in cached:
            return cached
    except (OSError, ValueError):
        pass
    result = extract(path)
    try:
        atomic_write(entry, json.dumps(result, ensure_ascii=False))
        stale = []
        for other in cache_dir.glob('*.json'):
            if other == entry:
                continue
            try:
                stale.append((other.stat().st_mtime, other.name, other))
            except OSError:
                pass
        stale.sort()
        for _, _, other in stale[:max(0, len(stale) + 1 - CACHE_LIMIT)]:
            other.unlink(missing_ok=True)
    except OSError:
        pass
    return result
