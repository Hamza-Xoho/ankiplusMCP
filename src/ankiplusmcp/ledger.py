"""Refactor ledger: keep the "before" of notes the host read from the Anki MCP, and compare a readback with it.

Nothing here reads or writes the collection; the host supplies notes_info and cards_stats output.
"""
import re
from datetime import datetime, timezone
from .store import DomainError

CLOZE = re.compile(r'\{\{c(\d+)::(.*?)\}\}', re.S)
IMG = re.compile(r'<img[^>]*\bsrc="([^"]+)"', re.I)
SRC = re.compile(r'<div class="src">.*?</div>', re.S | re.I)
TAG = re.compile(r'<[^>]+>')
LABEL = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_-]{0,79}$')
FRONT_NAMES = ('Text', 'Occlusion', 'Front')
EXTRA_NAMES = ('Extra', 'Back Extra', 'Back')


def _note(raw):
    """Normalise one notes_info note: fields may be {"value": ...} or plain strings."""
    nid = raw.get('noteId', raw.get('note_id', raw.get('id')))
    if not isinstance(nid, int): raise DomainError('INPUT', 'Each note needs its integer noteId.', 'Pass notes_info output unchanged.')
    fields = {}
    for name, value in (raw.get('fields') or {}).items():
        if isinstance(value, dict):
            if value.get('truncated'): raise DomainError('INPUT', f'Note {nid} field {name} is an excerpt.', 'Read the notes without excerpt_chars.')
            value = value.get('value', '')
        fields[name] = value if isinstance(value, str) else ''
    cards = [c for c in raw.get('cards') or [] if isinstance(c, int)]
    return {'noteId': nid, 'modelName': raw.get('modelName'), 'tags': list(raw.get('tags') or []),
            'fields': fields, 'cards': cards}


def _card(raw):
    cid = raw.get('cid', raw.get('cardId'))
    if not isinstance(cid, int): raise DomainError('INPUT', 'Each card needs its integer cid.', 'Pass cards_stats output unchanged.')
    return {'cid': cid, 'nid': raw.get('nid', raw.get('note')), 'type': raw.get('type'),
            'queue': raw.get('queue'), 'interval': raw.get('interval', raw.get('ivl'))}


def _field(fields, names):
    return next((fields[n] for n in names if n in fields), '')


def _answers(text):
    return {n: a.split('::')[0].strip() for n, a in CLOZE.findall(text)}


def _words(extra):
    return len(TAG.sub(' ', SRC.sub('', extra)).split())


class Ledger:
    def _ledger_path(self, label, name):
        if not LABEL.match(label): raise DomainError('INPUT', 'Label must be letters, digits, _ or -.', 'Use a lecture code such as L004.')
        return f'refactor/{label}/{name}.json'

    def save_snapshot(self, workspace, label, notes, cards=None):
        before = {'label': label, 'saved_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
                  'notes': {str(n['noteId']): n for n in map(_note, notes)},
                  'cards': {str(c['cid']): c for c in map(_card, cards or [])}}
        relative = self._ledger_path(label, 'before')
        with self.store.edit(workspace):
            if self.store.path(workspace, relative).exists():
                raise DomainError('EXISTS', f'A snapshot for {label} already exists.', 'Use a new label; the first snapshot is the one that makes edits reversible.')
            self.store.write_json(workspace, relative, before)
        return {'snapshot': relative, 'notes': len(before['notes']), 'cards': len(before['cards'])}

    def compare_readback(self, workspace, label, notes, cards=None, media_names=None,
                         required_tags=None, changed_answers_ok=None):
        relative = self._ledger_path(label, 'before')
        if not self.store.path(workspace, relative).exists():
            raise DomainError('SNAPSHOT', f'No snapshot for {label}.', 'Call save_snapshot before writing.')
        before = self.store.read_json(workspace, relative)
        after = {str(n['noteId']): n for n in map(_note, notes)}
        after_cards = {str(c['cid']): c for c in map(_card, cards or [])}
        allowed = {str(n) for n in changed_answers_ok or []}
        required = list(required_tags or [])
        media = set(media_names) if media_names is not None else None
        problems, new_notes, images = [], [], set()
        words_before = words_after = compared = 0
        def problem(nid, code, message): problems.append({'note_id': int(nid), 'code': code, 'message': message})
        for nid, note in after.items():
            front = _field(note['fields'], FRONT_NAMES); extra = _field(note['fields'], EXTRA_NAMES)
            images.update(IMG.findall(extra)); images.update(IMG.findall(_field(note['fields'], ('Image',))))
            if front.count('{{c') != front.count('}}') and note.get('modelName') != 'Image Occlusion':
                problem(nid, 'SYNTAX', 'Unbalanced cloze braces.')
            numbers = {n for n, _ in CLOZE.findall(front)}
            if note['cards'] and numbers and len(note['cards']) < len(numbers):
                problem(nid, 'CARD_COUNT', f'{len(numbers)} cloze numbers but {len(note["cards"])} cards.')
            if required and not any(t in note['tags'] for t in required):
                problem(nid, 'UNTAGGED', f'None of {", ".join(required)} is on the note.')
            old = before['notes'].get(nid)
            if not old: new_notes.append(int(nid)); continue
            old_front = _field(old['fields'], FRONT_NAMES)
            if 'Occlusion' in old['fields']:
                if old['fields'].get('Occlusion') != note['fields'].get('Occlusion'): problem(nid, 'OCCLUSION_CHANGED', 'Occlusion masks changed.')
            else:
                a, b = _answers(old_front), _answers(front)
                for n in sorted(set(a) - set(b), key=int): problem(nid, 'CLOZE_LOST', f'c{n} ({a[n]}) is gone; its card is now empty.')
                if nid not in allowed:
                    for n in sorted(set(a) & set(b), key=int):
                        if a[n] != b[n]: problem(nid, 'ANSWER_CHANGED', f'c{n}: "{a[n]}" -> "{b[n]}".')
                for n in sorted(set(b) - set(a), key=int): problems.append({'note_id': int(nid), 'code': 'CLOZE_ADDED', 'message': f'c{n} ({b[n]}) adds a new card.', 'severity': 'info'})
            old_extra = _field(old['fields'], EXTRA_NAMES)
            if old_extra or extra:
                words_before += _words(old_extra); words_after += _words(extra); compared += 1
        for nid in sorted(set(before['notes']) - set(after), key=int):
            problem(nid, 'NOT_READ_BACK', 'In the snapshot but not in the readback (deleted, or not fetched).')
        for cid, card in after_cards.items():
            old = before['cards'].get(cid)
            if not old: continue
            if (old.get('type') or 0) > 0 and card.get('type') == 0:
                problem(card.get('nid') or 0, 'HISTORY_RESET', f'Card {cid} was studied and is new again.')
            elif isinstance(old.get('interval'), int) and isinstance(card.get('interval'), int) and card['interval'] < old['interval'] and old['interval'] > 0 and card['interval'] == 0:
                problem(card.get('nid') or 0, 'HISTORY_RESET', f'Card {cid} interval fell from {old["interval"]} to 0.')
        missing = sorted(images - media) if media is not None else None
        for name in missing or []:
            problems.append({'note_id': 0, 'code': 'MISSING_MEDIA', 'message': f'{name} is referenced but not in the collection media.'})
        report = {'label': label, 'checked_notes': len(after), 'new_notes': new_notes,
                  'problems': [dict(p, severity=p.get('severity', 'problem')) for p in problems],
                  'problem_count': sum(p.get('severity', 'problem') == 'problem' for p in problems),
                  'extra_words_avg': {'before': round(words_before/compared) if compared else None,
                                      'after': round(words_after/compared) if compared else None},
                  'images_referenced': sorted(images),
                  'media_checked': media is not None,
                  **({} if media is not None else {'next': 'Pass media_names from the Anki MCP get_media_files_names to check every image exists.'})}
        with self.store.edit(workspace):
            self.store.write_json(workspace, self._ledger_path(label, 'readback'), {'notes': after, 'cards': after_cards})
            self.store.write_json(workspace, self._ledger_path(label, 'report'), report)
        if len(report['problems']) > 100: report = {**report, 'problems': report['problems'][:100], 'problems_truncated': True,
                                                     'full_report': self._ledger_path(label, 'report')}
        return report
