"""The AnkiPlus Cloze note type kit and the AnKing-look warnings. Never contacts Anki."""
import html
import re
from pathlib import Path

KIT = Path(__file__).parent/'notetype'
NAME = 'AnkiPlus Cloze'
FIELDS = ['Text', 'Extra']
STYLE_VERSION = 1
MARKER = re.compile(r'/\*\s*ankiplus-style\s+(\d+)\s*\*/')


def note_type_kit(existing_css=None):
    """Everything the Anki MCP's create_model needs, plus how a student's current CSS compares."""
    kit = {'model_name': NAME, 'in_order_fields': FIELDS, 'is_cloze': True,
           'card_templates': [{'Name': 'Cloze', 'Front': (KIT/'front.html').read_text(),
                               'Back': (KIT/'back.html').read_text()}],
           'css': (KIT/'style.css').read_text(), 'style_version': STYLE_VERSION,
           'how_to_use': ('Create it with the Anki MCP create_model, passing model_name, in_order_fields, '
                          'card_templates, css and is_cloze as given. Only add it, never overwrite a note type the '
                          'student already has; restyling theirs needs their OK and a saved copy of their CSS.')}
    if existing_css is not None:
        found = MARKER.search(existing_css)
        version = int(found.group(1)) if found else None
        kit['existing'] = {'style_version': version, 'is_ankiplus_style': version is not None,
                           'up_to_date': version is not None and version >= STYLE_VERSION}
    return kit


TAG = re.compile(r'<[^>]+>')
CLOZE = re.compile(r'\{\{c(\d+)::(.*?)\}\}', re.S)
SRC = re.compile(r'<div class="src">.*?</div>', re.S | re.I)
SOURCE_TALK = re.compile(r"\b(the )?(slides?|lecture|lecturer|textbook|book|gray's|guyton|netter|robbins)\s+"
                         r"(says?|states?|shows?|mentions?|notes?|describes?)\b|\baccording to\b", re.I)
BREAKS = re.compile(r'<br\s*/?>|</p>|</div>|</li>', re.I)
EXTRA_NAMES = ('Extra', 'Back Extra', 'Back')
MAX_BLANKS, MAX_EXTRA_LINES, MAX_EXTRA_WORDS = 2, 3, 45


def _text(value):
    return html.unescape(TAG.sub(' ', value))


def look_warnings(card):
    """Warnings, never blockers: places a card drifts from the AnKing Step shape."""
    if card.get('kind') != 'cloze' or card.get('question') is not None: return []
    fields = card['fields']
    front_name = 'Text' if 'Text' in fields else next(iter(fields))
    front = fields[front_name]
    out = []
    def warn(code, message): out.append({'code': code, 'severity': 'warn', 'message': message})
    outside = CLOZE.sub(' ', front)
    if not re.search(r'<b>|<strong>', outside, re.I):
        warn('LOOK_BOLD', 'No bold subject outside the blanks.')
    numbers = {n for n, _ in CLOZE.findall(front)}
    if len(numbers) > MAX_BLANKS:
        warn('LOOK_BLANKS', f'{len(numbers)} cloze numbers; AnKing-style fronts usually have one or two.')
    extra_name = next((n for n in EXTRA_NAMES if n in fields and n != front_name), None)
    if extra_name and fields[extra_name].strip():
        extra = fields[extra_name]
        body = SRC.sub('', extra)
        lines = [line for line in BREAKS.split(re.sub(r'<img[^>]*>', '', body, flags=re.I)) if _text(line).strip()]
        if len(lines) > MAX_EXTRA_LINES:
            warn('LOOK_EXTRA_LINES', f'{extra_name} has {len(lines)} lines of text; keep it to three or fewer, or a figure.')
        words = len(_text(re.sub(r'<img[^>]*>', '', body, flags=re.I)).split())
        if words > MAX_EXTRA_WORDS:
            warn('LOOK_EXTRA_WORDS', f'{extra_name} has {words} words; backs are read in a few seconds.')
        if SOURCE_TALK.search(_text(body)):
            warn('LOOK_SOURCE_TALK', f'{extra_name} talks about its source in the text; put the source in the footer.')
        if not SRC.search(extra):
            warn('LOOK_FOOTER', f'{extra_name} has no <div class="src"> source footer.')
    return out
