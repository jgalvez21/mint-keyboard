"""Keeps track of the word being typed and applies autocorrect."""

ENDS = set(" \n\t.,;:!?)]}\"»…")
SENTENCE = set(".!?")


class Typer:
    def __init__(self, keys, words, lang="en"):
        self.keys, self.words, self.lang = keys, words, lang
        self.autocorrect = self.suggest = self.autocap = True
        self.kind = "text"
        self.reset()

    def reset(self):
        """Something else moved the cursor: forget what is before it."""
        self.word = ""
        self.undo = None            # (typed, replacement, ending)
        self.auto_space = False
        self.sentence = None        # None | "end" (after . ! ?) | "start" (then a space)

    @property
    def smart(self):
        return self.kind == "text"

    @property
    def wants_capital(self):
        return self.smart and self.autocap and not self.word and self.sentence == "start"

    def chips(self):
        """[(label, action, highlighted)] for the bar above the keys."""
        if not self.smart:
            return []
        if self.undo:
            return [("↶ " + self.undo[0], "undo", False)]
        if not self.word or not self.suggest:
            return []
        out, fix = self.words.suggestions(self.word, self.lang)
        fix = fix if self.autocorrect else None
        return [(w, "pick:" + w, w == fix) for w in out]

    def char(self, c):
        if c in ENDS:
            return self._end(c)
        self.undo = None
        self.auto_space = False
        self.sentence = None
        self.keys.text(c)
        if self.smart and (c.isalpha() or (c == "'" and self.word)):
            self.word += c
        else:
            self.word = "" if not c.isalnum() else self.word + c

    def _end(self, c):
        word, self.word, self.undo = self.word, "", None
        if self.auto_space and c in ".,;:!?)…":
            self.keys.press("backspace")        # "word ." becomes "word."
        self.auto_space = False
        if word and self.smart:
            fix = self.words.correction(word, self.lang) if self.autocorrect else None
            if fix and fix != word:
                self._swap(word, fix)
                self.undo = (word, fix, c)
            else:
                self.words.used(word)
        if c == "\n":
            self.keys.press("enter")
            self.undo = None
        elif c == "\t":
            self.keys.press("tab")
            self.undo = None
        else:
            self.keys.text(c)
        if c in SENTENCE:
            self.sentence = "end"
        elif c == "\n" or (c == " " and self.sentence == "end"):
            self.sentence = "start"
        elif c != " ":
            self.sentence = None

    def _swap(self, old, new):
        """Replace old, just before the cursor, sending as little as possible."""
        same = 0
        while same < min(len(old), len(new)) and old[same] == new[same]:
            same += 1
        if len(old) > same:
            self.keys.press("backspace", len(old) - same)
        self.keys.text(new[same:])

    def backspace(self):
        self.auto_space = False
        self.sentence = None
        self.undo = None
        self.keys.press("backspace")
        self.word = self.word[:-1]

    def pick(self, word):
        self._swap(self.word, word)
        self.keys.text(" ")
        self.words.used(word)
        self.word, self.undo, self.auto_space, self.sentence = "", None, True, None

    def undo_fix(self):
        if self.undo:
            typed, fix, end = self.undo
            self._swap(fix + end, typed + end)
            self.words.used(typed, keep=True)
            self.undo = None
