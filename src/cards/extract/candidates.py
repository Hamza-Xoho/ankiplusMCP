"""Rank extracted figures as image-occlusion candidates; heuristic, never authority.

Runs once OCR has finished. Each figure gets a `quality` record saying whether it
repeats an earlier figure, looks like page furniture (a logo, a title banner, a
slide of text) and how many of its OCR labels look clean. Figures that are neither
and have enough clean labels become candidates, most labels first. The drafter
still inspects every candidate image before building masks.
"""
import hashlib
import re
from pathlib import Path
from .ocr import garbled

MIN_CLEAN_LABELS = 3      # fewer labels rarely make a worthwhile occlusion note
CLEAN_CONF = 70           # below this, OCR labels are mostly misreads
NEAR_DUPLICATE_BITS = 4   # dHash Hamming distance treated as the same picture
SAME_LABELS = .8          # share of clean labels two figures must have in common to be one figure
SHORTLIST = 12


def dhash(path):
    """64-bit difference hash: survives re-encoding and rescaling of the same picture."""
    from PIL import Image
    with Image.open(path) as image:
        pixels = image.convert('L').resize((9, 8), Image.LANCZOS).tobytes()
    bits = 0
    for row in range(8):
        for col in range(8):
            bits = bits << 1 | (pixels[row * 9 + col] > pixels[row * 9 + col + 1])
    return bits


def label_issue(region):
    """Why an OCR region is not a clean label, or None."""
    if region.get('conf', 0) < CLEAN_CONF: return 'low_confidence'
    if garbled(region.get('text', '')): return 'garbled'
    return None


def _key(text):
    return ' '.join(re.findall(r'[a-z0-9]+', text.casefold()))


def clean_labels(figure):
    labels, seen = [], set()
    for region in figure.get('ocr_labels') or []:
        if not isinstance(region, dict) or label_issue(region): continue
        text = ' '.join(region.get('text', '').split())
        if _key(text) and _key(text) not in seen:
            seen.add(_key(text)); labels.append(text)
    return labels


def _words(text):
    return re.findall(r'[a-z]{3,}', text.casefold())


def _chrome(figure, slide, clean, seen_on):
    """Why a figure is page furniture rather than a teaching diagram, or None."""
    x0, y0, x1, y1 = figure.get('bbox') or (0, 0, 1, 1)
    width, height = max(x1 - x0, 1e-6), max(y1 - y0, 1e-6)
    if seen_on >= 3 and len(clean) < MIN_CLEAN_LABELS:
        return 'logo'                    # one small picture repeated across the deck
    if len(clean) < MIN_CLEAN_LABELS and ((width / height >= 4 and height < .25) or (width < .25 and height > .8)):
        return 'banner'                  # title bar, or a side strip on divider slides'
    if clean and sum(len(l.split()) for l in clean) / len(clean) > 6:
        return 'text_slide'              # "labels" that are sentences: OCR is reading a text box
    if width * height >= .85:
        # A whole-slide crop whose labels are the slide's own text (title or text slide).
        words = set(_words(slide.get('text', '')) + _words(slide.get('title', '')))
        labels = [l for l in clean if _words(l)]
        if labels and sum(all(w in words for w in _words(l)) for l in labels) / len(labels) >= .5:
            return 'text_slide'
    return None


def assess(slides, source_dir):
    """Annotate every figure in `slides` with `quality`; return the ranked candidate list.

    `source_dir` is the folder that figure `file` paths are relative to."""
    figures = [(slide, figure) for slide in slides for figure in slide.get('figures') or []]
    digests, hashes, labels = {}, {}, {}
    for _, figure in figures:
        ident = figure['fig_id']
        labels[ident] = clean_labels(figure)
        try:
            path = Path(source_dir) / figure['file']
            digests[ident], hashes[ident] = hashlib.sha256(path.read_bytes()).hexdigest(), dhash(path)
        except (OSError, ValueError, KeyError):
            digests[ident] = hashes[ident] = None

    def same(a, b):
        if digests[a] and digests[a] == digests[b]: return True
        if hashes[a] is not None and hashes[b] is not None and bin(hashes[a] ^ hashes[b]).count('1') <= NEAR_DUPLICATE_BITS:
            return True
        # The same diagram cropped differently: nearly the same labels.
        la, lb = {_key(t) for t in labels[a]}, {_key(t) for t in labels[b]}
        return min(len(la), len(lb)) >= MIN_CLEAN_LABELS and len(la & lb) / len(la | lb) >= SAME_LABELS

    def crop(a, b):
        """Figures a and b sit one inside the other on the same slide and share most labels."""
        fa, fb = figure_of[a], figure_of[b]
        if slide_of[a] != slide_of[b] or not (fa.get('bbox') and fb.get('bbox')): return False
        def within(x, y):
            return x[0] >= y[0] - .02 and x[1] >= y[1] - .02 and x[2] <= y[2] + .02 and x[3] <= y[3] + .02
        if not (within(fa['bbox'], fb['bbox']) or within(fb['bbox'], fa['bbox'])): return False
        la, lb = set(_words(' '.join(labels[a]))), set(_words(' '.join(labels[b])))
        small = min(la, lb, key=len)
        return bool(small) and len(la & lb) >= .5 * len(small)

    def area(ident):
        x0, y0, x1, y1 = figure_of[ident].get('bbox') or (0, 0, 1, 1)
        return (x1 - x0) * (y1 - y0)

    figure_of = {f['fig_id']: f for _, f in figures}
    slide_of = {f['fig_id']: s['n'] for s, f in figures}
    order = {f['fig_id']: i for i, (_, f) in enumerate(figures)}
    pairs = {f['fig_id']: [g['fig_id'] for _, g in figures if g is not f and same(f['fig_id'], g['fig_id'])]
             for _, f in figures}
    crops = {i: [o for o in figure_of if o != i and crop(i, o)] for i in figure_of}
    chrome = {}
    for slide, figure in figures:
        ident = figure['fig_id']
        seen_on = len({slide['n'], *(slide_of[o] for o in pairs[ident])})
        chrome[ident] = _chrome(figure, slide, labels[ident], seen_on)

    def keeps_over(o, i):
        """Of two copies, keep the one with more clean labels, then the tighter crop, then the earlier."""
        return (-len(labels[o]), area(o), order[o]) < (-len(labels[i]), area(i), order[i])

    candidates = []
    for slide, figure in figures:
        ident = figure['fig_id']
        clean = labels[ident]
        regions = [r for r in figure.get('ocr_labels') or [] if isinstance(r, dict)]
        quality = {'clean_labels': len(clean),
                   'suspect_labels': [r.get('text', '') for r in regions if label_issue(r)][:10]}
        # A copy of page chrome is not an original; a chrome figure is never anyone's original.
        original = next((o for o in pairs[ident] if order[o] < order[ident] and not chrome[o]), None) or \
            next((o for o in crops[ident] if not chrome[o] and keeps_over(o, ident)), None)
        if chrome[ident]: quality['chrome'] = chrome[ident]
        elif original: quality['duplicate_of'] = original
        figure['quality'] = quality
        if chrome[ident] or original or len(clean) < MIN_CLEAN_LABELS: continue
        same_figure = list(dict.fromkeys(pairs[ident] + crops[ident]))
        candidates.append({'fig_id': ident, 'slide': slide['n'], 'title': slide.get('title', ''),
                           'clean_labels': len(clean), 'labels': clean[:15],
                           **({'same_figure': same_figure} if same_figure else {})})
    candidates.sort(key=lambda c: (-c['clean_labels'], c['slide']))
    for rank, candidate in enumerate(candidates, 1):
        candidate['rank'] = rank
    return candidates


def summary(slides, candidates, limit=SHORTLIST):
    """Compact counts and the top of the shortlist, small enough for a job result."""
    quality = [f.get('quality') or {} for s in slides for f in s.get('figures') or []]
    return {'figures': len(quality),
            'duplicates': sum('duplicate_of' in q for q in quality),
            'page_chrome': sum('chrome' in q for q in quality),
            'occlusion_candidates': len(candidates),
            'top_candidates': [{'fig_id': c['fig_id'], 'slide': c['slide'], 'clean_labels': c['clean_labels'],
                                'labels': ', '.join(c['labels'])[:160]} for c in candidates[:limit]],
            'next': ('Labelled diagrams worth image occlusion, best first. Inspect each with get_figure and '
                     'get_image before building masks; the full list is source/occlusion_candidates.json.'
                     if candidates else 'No figure has enough clean OCR labels for image occlusion.')}
