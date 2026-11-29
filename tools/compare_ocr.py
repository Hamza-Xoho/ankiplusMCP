"""Compare the Tesseract and OCRia-nano OCR backends on real lecture PDFs.

    compare_ocr.py <out.json> <lecture.pdf> [<lecture.pdf> ...] [--pages N]

Two tests per PDF, each run once per backend:

1. Page test (objective). Each slide with a text layer is rendered to an image at 2x and
   OCR'd as a scan would be (`page_words`). The slide's own text layer is the answer key:
   we report word recall, and recall on "hard" tokens (Greek letters, sub/superscripts,
   digits mixed with letters, e.g. β1, Na+, CO2, Ca2+).
2. Figure test (what occlusion uses). Every embedded figure is exported and run through
   `extract` (label filtering included). Reports labels found and time; the labels are saved
   in the JSON so a person can compare them side by side.

Timings are wall-clock per page/figure with one worker, no cache, after a warm-up call.
"""
import json
import os
import re
import sys
import tempfile
import time
import unicodedata
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / 'src'))

BACKENDS = ('tesseract', 'ocria-nano')
GREEK = set('αβγδεζηθικλμνξοπρστυφχψωΑΒΓΔΕΖΗΘΙΚΛΜΝΞΟΠΡΣΤΥΦΧΨΩ')
SUBSUP = set('₀₁₂₃₄₅₆₇₈₉₊₋⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻')


def norm(token):
    """NFKC folds β₁ to β1 and Ca²⁺ to Ca2+, so both engines are judged on content."""
    t = unicodedata.normalize('NFKC', token).lower()
    return t.strip('.,:;()[]{}"\'“”‘’•·-–—')


def tokens(text):
    return [n for n in (norm(t) for t in text.split()) if n]


def is_hard(raw):
    if any(c in GREEK or c in SUBSUP for c in raw):
        return True
    n = norm(raw)
    return bool(re.search(r'[a-z]', n) and re.search(r'[0-9+]', n))


def recall(truth, found):
    from collections import Counter
    have = Counter(found)
    hit = 0
    for t in truth:
        if have[t] > 0:
            hit += 1; have[t] -= 1
    return hit, len(truth)


def page_test(pdf, backend, max_pages):
    import pymupdf
    from PIL import Image
    from cards.extract import ocr
    doc = pymupdf.open(pdf)
    rows = []
    for n, page in enumerate(doc, 1):
        if max_pages and n > max_pages:
            break
        truth_raw = page.get_text().split()
        if len(truth_raw) < 5:
            continue
        pix = page.get_pixmap(matrix=pymupdf.Matrix(2, 2), alpha=False)
        image = Image.frombytes('RGB', (pix.width, pix.height), pix.samples)
        t0 = time.perf_counter()
        words = ocr.page_words(image, 20, 1)
        dt = time.perf_counter() - t0
        found = tokens(' '.join(w['text'] for w in words))
        truth = tokens(' '.join(truth_raw))
        hard_raw = [t for t in truth_raw if is_hard(t)]
        hard = [n for n in (norm(t) for t in hard_raw) if n]
        h_hit, h_all = recall(hard, found)
        missed_hard = sorted(set(hard) - set(found))
        w_hit, w_all = recall(truth, found)
        rows.append({'page': n, 'seconds': round(dt, 3), 'words': w_all, 'word_hits': w_hit,
                     'hard': h_all, 'hard_hits': h_hit, 'missed_hard': missed_hard[:20]})
    return rows


class _Build:
    """The one method of a build folder that figures.export uses."""
    def __init__(self, root): self.root = Path(root)
    def path(self, rel): return self.root / rel


def export_figures(pdf, workdir):
    """Embedded figures at OCR resolution, via the same exporter extraction uses."""
    import pymupdf
    from cards.extract.figures import export
    build = _Build(workdir)
    paths = []
    for page in pymupdf.open(pdf):
        for f in export(page, build):
            paths.append(build.path('source/' + f['file']))
    return paths


def run_figures(paths, backend):
    from cards.extract import ocr
    rows = []
    for p in paths:
        t0 = time.perf_counter()
        try:
            r = ocr.extract(p)
            err = None
        except Exception as exc:
            r, err = {'regions': []}, str(exc)
        dt = time.perf_counter() - t0
        rows.append({'figure': p.name, 'seconds': round(dt, 3),
                     'labels': [x['text'] for x in r['regions']], 'error': err})
    return rows


def warm_up(backend):
    from PIL import Image, ImageDraw
    from cards.extract import ocr
    im = Image.new('RGB', (400, 120), 'white')
    ImageDraw.Draw(im).text((10, 40), 'Warm up beta 1', fill='black')
    t0 = time.perf_counter()
    ocr.page_words(im, 20, 1)
    return round(time.perf_counter() - t0, 3)


def main(argv):
    out = Path(argv[0])
    pdfs = [Path(a) for a in argv[1:] if not a.startswith('--')]
    max_pages = int(argv[argv.index('--pages') + 1]) if '--pages' in argv else 0
    pdfs = [p for p in pdfs if p.suffix.lower() == '.pdf']
    report = {'pdfs': [p.name for p in pdfs], 'backends': {}}
    with tempfile.TemporaryDirectory() as tmp:
        figs = {}
        for pdf in pdfs:
            try:
                figs[pdf] = export_figures(pdf, Path(tmp) / pdf.stem)
            except Exception as exc:
                print(f'figure export unavailable for {pdf.name}: {exc}', file=sys.stderr)
                figs[pdf] = []
        for backend in BACKENDS:
            os.environ['ANKIPLUSMCP_OCR_BACKEND'] = backend
            from cards.extract import ocr
            ocr._PARSER.clear()
            try:
                first = warm_up(backend)
            except Exception as exc:
                report['backends'][backend] = {'error': str(exc)}
                print(f'{backend}: unavailable: {exc}', file=sys.stderr)
                continue
            b = {'first_call_seconds': first, 'pdfs': {}}
            for pdf in pdfs:
                print(f'{backend}: {pdf.name}', file=sys.stderr)
                b['pdfs'][pdf.name] = {'pages': page_test(pdf, backend, max_pages),
                                       'figures': run_figures(figs[pdf], backend)}
            pages = [r for d in b['pdfs'].values() for r in d['pages']]
            figrows = [r for d in b['pdfs'].values() for r in d['figures']]
            def tot(k): return sum(r[k] for r in pages)
            b['summary'] = {
                'pages': len(pages),
                'word_recall': round(tot('word_hits') / max(tot('words'), 1), 3),
                'hard_recall': round(tot('hard_hits') / max(tot('hard'), 1), 3),
                'hard_tokens': tot('hard'),
                'sec_per_page': round(tot('seconds') / max(len(pages), 1), 3),
                'figures': len(figrows),
                'labels_found': sum(len(r['labels']) for r in figrows),
                'sec_per_figure': round(sum(r['seconds'] for r in figrows) / max(len(figrows), 1), 3),
                'figure_errors': sum(1 for r in figrows if r['error']),
            }
            report['backends'][backend] = b
    out.write_text(json.dumps(report, ensure_ascii=False, indent=1))
    for name, b in report['backends'].items():
        print(name, json.dumps(b.get('summary', b), ensure_ascii=False))


if __name__ == '__main__':
    main(sys.argv[1:])
