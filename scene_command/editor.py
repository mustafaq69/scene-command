"""The text being typed: cursor, selection and where each letter sits on the screen."""
import re

from . import arabic


class Editor:
    def __init__(self):
        self.text = ''
        self.pos = self.anchor = 0      # the selection runs between the two

    @property
    def span(self):
        return min(self.pos, self.anchor), max(self.pos, self.anchor)

    @property
    def selected(self):
        a, b = self.span
        return self.text[a:b]

    def set(self, text):
        self.text = text
        self.pos = self.anchor = len(text)

    def go(self, i, keep=False):
        self.pos = max(0, min(len(self.text), i))
        if not keep:
            self.anchor = self.pos

    def insert(self, s):
        a, b = self.span
        self.text = self.text[:a] + s + self.text[b:]
        self.go(a + len(s))

    def erase(self, step, word=False):
        """step -1 is backspace, 1 is delete. A selection is always removed first."""
        if self.pos == self.anchor:
            self.go(self.next_word(step) if word else self.pos + step, keep=True)
        self.insert('')

    def next_word(self, step):
        if step > 0:
            return self.pos + re.match(r'\s*\S*', self.text[self.pos:]).end()
        return len(re.sub(r'\S*\s*$', '', self.text[:self.pos], count=1))

    def word_at(self, i):
        """The word around a place in the text, without its spaces."""
        for m in re.finditer(r'\S+', self.text):
            if m.start() <= i <= m.end():
                return m.span()
        return i, i

    def select(self, a, b):
        self.anchor, self.pos = a, b


class Line:
    """One drawn line. Knows the left and right edge of every letter and which text it stands for."""

    def __init__(self, text, start, end, measure, left, right):
        self.start, self.end = start, end
        self.rtl = bool(arabic.AR.search(text[start:end])) or start == end and bool(arabic.AR.search(text))
        glyphs = arabic.layout(text[start:end])
        self.shown = ''.join(g[0] for g in glyphs)
        # measured with a mark behind it, so that spaces at the end count
        bar = measure('|')
        edge = [0] + [measure(self.shown[:i + 1] + '|') - bar for i in range(len(glyphs))]
        self.x = right - edge[-1] if self.rtl else left
        self.cells = [(self.x + edge[i], self.x + edge[i + 1], start + a, start + b, r) for i, (_, a, b, r) in enumerate(glyphs)]

    def caret(self, i):
        for x0, x1, a, b, rtl in self.cells:
            if a <= i < b:
                return x1 if rtl else x0
        for x0, x1, a, b, rtl in self.cells:
            if b == i:
                return x0 if rtl else x1
        return self.x

    def hit(self, x):
        if not self.cells:
            return self.start
        if x < self.cells[0][0]:
            return self.end if self.rtl else self.start
        for x0, x1, a, b, rtl in self.cells:
            if x < x1:
                return a if (x > (x0 + x1) / 2) == rtl else b
        return self.start if self.rtl else self.end

    def marked(self, a, b):
        """Stretches to paint for the selected text a..b."""
        out = []
        for x0, x1, s, e, _ in self.cells:
            if s < b and e > a:
                if out and abs(out[-1][1] - x0) < .5:
                    out[-1][1] = x1
                else:
                    out.append([x0, x1])
        return out


def lines(text, width, measure, left, right):
    """Break the text at spaces. Every letter of the text belongs to exactly one line."""
    cuts, start = [], 0
    for m in re.finditer(r'\S+\s*', text):
        if m.start() > start and len(text[start:m.end()].rstrip()) > width:
            cuts.append((start, m.start()))
            start = m.start()
    cuts.append((start, len(text)))
    return [Line(text, a, b, measure, left, right) for a, b in cuts]


def line_of(rows, i):
    return next((n for n, l in enumerate(rows) if i < l.end), len(rows) - 1)


def hit(rows, n, x):
    """The place in the text for a click on line n."""
    n = max(0, min(len(rows) - 1, n))
    i = rows[n].hit(x)
    # the space that ends a broken line: stay on the line that was clicked
    return i - 1 if n < len(rows) - 1 and i == rows[n].end else i
