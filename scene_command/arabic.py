"""Blender draws Arabic left to right, so shape and reorder the text before showing it."""
import re
import unicodedata

FORMS = {}
for cp in range(0xFE70, 0xFEFD):
    d = unicodedata.decomposition(chr(cp)).split()
    if len(d) >= 2 and d[0][0] == '<' and d[1] != '0020' and d[1] != '0640':
        FORMS.setdefault(''.join(chr(int(x, 16)) for x in d[1:]), {})[d[0][1:-1]] = chr(cp)
MARKS = re.compile('[\u064b-\u065f\u0670]')
AR = re.compile('[\u0600-\u06ff\ufb50-\ufdff\ufe70-\ufeff]')
SWAP = str.maketrans('()[]{}<>«»', ')(][}{><»«')


def _shape(word):
    """-> [(shape, number of letters it stands for)]"""
    units, i = [], 0
    while i < len(word):
        two = word[i:i + 2]
        n = 2 if len(two) == 2 and two in FORMS else 1
        units.append(word[i:i + n])
        i += n
    out = []
    for i, u in enumerate(units):
        f = FORMS.get(u)
        if not f:
            out.append((u, len(u)))
            continue
        prev = i > 0 and (units[i - 1] == '\u0640' or 'initial' in FORMS.get(units[i - 1], {}))
        nxt = i + 1 < len(units) and 'initial' in f and (units[i + 1] == '\u0640' or 'final' in FORMS.get(units[i + 1], {}))
        out.append((f.get(('medial' if nxt else 'final') if prev else ('initial' if nxt else 'isolated'), u), len(u)))
    return out


def layout(text):
    """One line from left to right as it is drawn: [(shape, start, end, right to left)], where
    start and end say which letters of the text the shape stands for."""
    if not AR.search(text):
        return [(c, i, i + 1, False) for i, c in enumerate(text)]
    at = [i for i, c in enumerate(text) if not MARKS.match(c)]
    plain = ''.join(text[i] for i in at)
    at.append(len(text))    # a vowel mark belongs to the letter before it
    out = []
    # left-to-right runs: latin words and numbers, with the spaces and signs between them
    runs = re.finditer(r'[A-Za-z0-9](?:[A-Za-z0-9_.,:%/+\-# ]*[A-Za-z0-9%])?|[^A-Za-z0-9]+', plain)
    for r in reversed(list(runs)):
        i = r.start()
        if re.match('[A-Za-z0-9]', r[0]):
            out += [(c, at[i + k], at[i + k + 1], False) for k, c in enumerate(r[0])]
            continue
        part = []
        for shape, n in _shape(r[0]):
            part.append((shape.translate(SWAP), at[i], at[i + n], True))
            i += n
        out += reversed(part)
    return out


def show(text):
    """One line, ready to be drawn left to right."""
    return ''.join(g[0] for g in layout(text))


def wrap(text, width):
    lines = []
    for para in text.splitlines():
        line = ''
        for w in para.split():
            if line and len(line) + 1 + len(w) > width:
                lines.append(line)
                line = w
            else:
                line = f'{line} {w}'.strip()
        if line:
            lines.append(line)
    return lines
