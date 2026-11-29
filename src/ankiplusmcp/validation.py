"""Technical cloze and native image-occlusion validation for every deletion."""
import re
from cards.check.lint import CLOZE
from cards.render.occlusion import ImageSource
from .models import Region


def cloze_errors(text):
    matches=list(CLOZE.finditer(text))
    errors=[]
    if not matches: errors.append('No valid cloze deletion found.')
    if any(int(m[1])<1 or not m[2].strip() for m in matches):
        errors.append('Every cloze needs a positive number and nonempty answer.')
    if '{{c' in CLOZE.sub('',text): errors.append('Malformed or unclosed cloze deletion.')
    return errors


def io_errors(fields):
    errors=cloze_errors(fields.get('Occlusion',''))
    image=ImageSource(); image.feed(fields.get('Image',''))
    if not image.source or re.search(r'[/\\\x00]|^[a-zA-Z][a-zA-Z0-9+.-]*:',image.source):
        errors.append('Image must contain an img element referencing an Anki media filename.')
    markup=fields.get('Occlusion','')
    if re.sub(r'<br\s*/?>|\s','',CLOZE.sub('',markup),flags=re.I):
        errors.append('Occlusion contains unsupported non-mask markup.')
    for match in CLOZE.finditer(markup):
        try:
            tokens=match[2].split(':')
            if tokens[:2]!=['image-occlusion','rect']: raise ValueError()
            pairs=[token.split('=',1) for token in tokens[2:]]
            values=dict(pairs)
            if len(pairs)!=5 or set(values)!={'left','top','width','height','oi'} or values['oi'] not in ('0','1'): raise ValueError()
            Region.model_validate({key:float(values[key]) for key in ('left','top','width','height')})
        except (ValueError,KeyError):
            errors.append('Every native occlusion mask needs valid fractional rectangle geometry and oi=0 or oi=1.')
    return errors


# Cheap mechanical quality warnings. They flag likely defects for the host to judge;
# they never block, because a shared stem or a three-part name can be deliberate.
def _plain(value):
    from cards.check.lint import plain
    return re.sub(r'\s+',' ',plain(value)).strip()


def _words(value):
    return re.findall(r'[^\W\d_]{4,}',value.lower())


def _whole(needle,haystack):
    return len(needle)>=3 and re.search(r'(?<!\w)'+re.escape(needle.lower())+r'(?!\w)',haystack.lower())


def _gives_away(visible,hidden,stems=True):
    """True when the visible text contains the hidden answer, holds most of one of its
    words (colipase inside procolipase), or, with stems, a different word sharing most
    of its stem (thyroid/thyropharyngeus). Ratios keep laterality compounds and other
    affix pairs (ipsilateral/lateral, hypertension/tension) quiet."""
    if _whole(hidden,visible): return True
    for x in _words(hidden):
        for y in _words(visible):
            if x==y: continue   # shared generic words (nerve, artery) reveal nothing on their own
            if len(y)>=6 and y in x and len(y)*10>=7*len(x): return True
            if not stems: continue
            common=len(next((p for p in (x[:n] for n in range(min(len(x),len(y)),0,-1)) if y.startswith(p)),''))
            if common>=5 and common*10>=7*min(len(x),len(y)): return True
    return False


def cloze_leak_warnings(text):
    """Warn when a cloze answer is readable from what its own card still shows:
    visible siblings, the surrounding text, or its own hint."""
    matches=list(CLOZE.finditer(text))
    answers=[(m[1],_plain(m[2])) for m in matches]
    hints={}
    for m in matches:
        # An either/or hint ("free or esterified?") offers the answer as a choice on purpose.
        if m[3] and not re.search(r'\bor\b|/',_plain(m[3]),re.I): hints.setdefault(m[1],[]).append(_plain(m[3]))
    stem=_plain(CLOZE.sub(' ',text))
    out,seen=[],set()
    for number,hidden in answers:
        if not hidden: continue
        for other,visible in answers:
            if other==number or (number,other) in seen or not visible: continue
            if _gives_away(visible,hidden):
                seen.add((number,other))
                out.append(('LEAK',f"c{number} '{hidden}' may be given away by visible c{other} '{visible}'"))
        for where,visible in (('stem',stem),('hint',' '.join(hints.get(number,[])))):
            if (number,where) not in seen and visible and _gives_away(visible,hidden,stems=where=='hint'):
                seen.add((number,where))
                out.append(('LEAK',f"c{number} '{hidden}' may be given away by "+('the visible text' if where=='stem' else 'its own hint')))
    return out


def cloze_list_warnings(text):
    """Warn when one cloze answer holds an unstructured list of three or more items."""
    out=[]
    for m in CLOZE.finditer(text):
        raw=re.sub(r'<br\s*/?>|</li>|</p>|</div>',',',m[2],flags=re.I)
        value=re.sub(r'(?<=\d),(?=\d)','',_plain(raw))   # 1,000 and 2,3,7,8-TCDD are one item
        items=[i for i in re.split(r'\s*(?:,|;|\band\b|\bor\b|&)\s*',value) if i.strip()]
        if len(items)>=3:
            out.append(('LIST',f"c{m[1]} holds a list of {len(items)} items; split it or cloze each item separately"))
    return out
