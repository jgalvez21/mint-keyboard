"""Suggestions and autocorrect for English and Spanish.

Small ranked word lists decide what is likely; the system's Hunspell
dictionaries decide what is spelled correctly.  Nothing leaves the computer.
"""
import ctypes
import json
import os
import unicodedata
from bisect import bisect_left

HERE = os.path.dirname(os.path.abspath(__file__))
DICT_DIRS = ["/usr/share/hunspell", "/usr/share/myspell/dicts"]
DICTS = {"en": ["en_US", "en_GB"], "es": ["es_ES", "es", "es_MX", "es_US", "es_AR"]}
LETTERS = {"en": "abcdefghijklmnopqrstuvwxyz'", "es": "abcdefghijklmnñopqrstuvwxyzáéíóúü"}

# Shortcuts that are spelled "correctly" or are too short to be guessed.
ALWAYS = {
    "en": {"i": "I", "im": "I'm", "ive": "I've", "dont": "don't", "cant": "can't", "wont": "won't",
           "didnt": "didn't", "doesnt": "doesn't", "isnt": "isn't", "wasnt": "wasn't", "arent": "aren't",
           "couldnt": "couldn't", "wouldnt": "wouldn't", "shouldnt": "shouldn't", "havent": "haven't",
           "hasnt": "hasn't", "thats": "that's", "whats": "what's", "youre": "you're", "theyre": "they're",
           "youve": "you've", "alot": "a lot", "teh": "the", "adn": "and"},
    "es": {"qeu": "que", "uqe": "que", "tambien": "también", "aqui": "aquí", "asi": "así",
           "dia": "día", "dias": "días", "mio": "mío"},
}

ROWS = ["qwertyuiop", "asdfghjklñ", "zxcvbnm"]
POS = {c: (x + y * 0.4, y) for y, row in enumerate(ROWS) for x, c in enumerate(row)}


def fold(s):
    """Lower case without accents; ñ stays a letter of its own."""
    out = []
    for c in s.lower():
        out.append(c if c == "ñ" else unicodedata.normalize("NFD", c)[0])
    return "".join(out)


def near(a, b):
    a, b = POS.get(fold(a)), POS.get(fold(b))
    return bool(a and b) and abs(a[0] - b[0]) <= 1.45 and abs(a[1] - b[1]) <= 1


class Hunspell:
    _lib = None

    def __init__(self, names):
        self.h = None
        lib = self._load()
        if not lib:
            return
        for d in DICT_DIRS:
            for n in names:
                aff, dic = (os.path.join(d, n + e) for e in (".aff", ".dic"))
                if os.path.exists(aff) and os.path.exists(dic):
                    self.h = lib.Hunspell_create(aff.encode(), dic.encode())
                    self.enc = lib.Hunspell_get_dic_encoding(self.h).decode()
                    self.dic = dic
                    return

    @classmethod
    def _load(cls):
        if cls._lib is None:
            for name in ("libhunspell-1.7.so.0", "libhunspell-1.8.so.0", "libhunspell.so"):
                try:
                    lib = ctypes.CDLL(name)
                except OSError:
                    continue
                lib.Hunspell_create.restype = ctypes.c_void_p
                lib.Hunspell_create.argtypes = [ctypes.c_char_p, ctypes.c_char_p]
                lib.Hunspell_spell.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
                lib.Hunspell_get_dic_encoding.restype = ctypes.c_char_p
                lib.Hunspell_get_dic_encoding.argtypes = [ctypes.c_void_p]
                cls._lib = lib
                break
            else:
                cls._lib = False
        return cls._lib

    def spell(self, w):
        if not self.h:
            return False
        try:
            return bool(self._lib.Hunspell_spell(self.h, w.encode(self.enc)))
        except (UnicodeEncodeError, LookupError):
            return False

    def stems(self):
        if not self.h:
            return
        with open(self.dic, encoding=self.enc, errors="ignore") as f:
            next(f, None)
            for line in f:
                w = line.split("/", 1)[0].split("\t", 1)[0].strip()
                if len(w) > 3 and w.isalpha() and w.islower():
                    yield w


class Lexicon:
    def __init__(self, lang):
        self.lang = lang
        self.last = (None, [])
        self.score = {}
        with open(os.path.join(HERE, "data", lang + ".txt"), encoding="utf-8") as f:
            for w in f.read().split():
                if w not in self.score:
                    self.score[w] = 9.0 - 5.0 * min(1.0, len(self.score) / 1500)
        self.lower = {}
        for w in self.score:
            self.lower.setdefault(w.lower(), w)
        self.spell = Hunspell(DICTS[lang])
        self.common = sorted((fold(w), w) for w in self.score)
        self.stems = sorted((fold(w), w) for w in self.spell.stems() if w not in self.score)

    @property
    def complete(self):
        return self.spell.h is not None

    def known(self, w):
        lw = w.lower()
        return lw in self.lower or self.spell.spell(lw) or (w != lw and self.spell.spell(w)) \
            or (lw == w and self.spell.spell(w.capitalize()))

    def edits(self, w):
        """Every spelling one slip away, with how unlikely the slip is."""
        out = {}

        def add(c, cost):
            if c != w and cost < out.get(c, 99):
                out[c] = cost
        n = len(w)
        for i in range(n):
            first = 0.5 if i == 0 else 0.0
            add(w[:i] + w[i + 1:], (0.55 if i and w[i] == w[i - 1] else 0.9) + first)
            if i < n - 1:
                add(w[:i] + w[i + 1] + w[i] + w[i + 2:], 0.6 + first / 2)
            for c in LETTERS[self.lang]:
                if fold(c) == fold(w[i]) or {c, w[i]} == {"n", "ñ"}:
                    cost = 0.15
                else:
                    cost = (0.6 if near(c, w[i]) else 1.1) + first
                add(w[:i] + c + w[i + 1:], cost)
        for i in range(n + 1):
            for c in LETTERS[self.lang]:
                doubled = (i and w[i - 1] == c) or (i < n and w[i] == c)
                add(w[:i] + c + w[i:], 0.5 if doubled or c == "'" else 0.85 + (0.4 if i == 0 else 0))
        return out

    def candidates(self, w, learned):
        key = (w, len(learned))
        if self.last[0] != key:             # asked twice for every key press
            self.last = (key, self._candidates(w, learned))
        return self.last[1]

    def _candidates(self, w, learned):
        found = {}
        for c, cost in self.edits(w).items():
            if c in self.lower:
                found[self.lower[c]] = self.score[self.lower[c]] - 5 * cost
            elif c in learned:
                found[c] = 5.0 - 5 * cost
            elif len(c) > 1 and self.spell.spell(c):
                found[c] = 2.5 - 5 * cost
        # Two missing accents or two slips: only against the common words.
        if len(w) >= 5 and not any(s > 1.5 for s in found.values()):
            for lw, word in self.lower.items():
                if abs(len(lw) - len(w)) <= 2 and lw[0] == w[0] and lw != w and distance2(w, lw):
                    found.setdefault(word, self.score[word] - 7.5)
        return sorted(found.items(), key=lambda kv: -kv[1])

    def complete_prefix(self, prefix, learned, limit):
        f = fold(prefix)
        out = [(w, self.score[w]) for w in _span(self.common, f)]
        out += [(w, 6.0 + min(n, 20) / 10) for w, n in learned.items() if fold(w).startswith(f)]
        if len(f) >= 3 and len(out) < limit:
            rare = _span(self.stems, f)[:200]
            out += [(w, 1.0 - 0.1 * len(w)) for w in rare]
        out.sort(key=lambda kv: -kv[1])
        return [w for w, _ in out if w.lower() != prefix.lower()][:limit]


def _span(items, f):
    lo = bisect_left(items, (f, ""))
    hi = bisect_left(items, (f + "\uffff", ""))
    return [w for _, w in items[lo:hi]]


def distance2(a, b):
    """True when a and b are at most two slips apart (swaps count once)."""
    prev2, prev = None, list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            v = min(prev[j] + 1, cur[-1] + 1, prev[j - 1] + (ca != cb))
            if i > 1 and j > 1 and ca == b[j - 2] and a[i - 2] == cb:
                v = min(v, prev2[j - 2] + 1)
            cur.append(v)
        if min(cur) > 2:
            return False
        prev2, prev = prev, cur
    return prev[-1] <= 2


def match_case(model, word):
    if len(model) > 1 and model.isupper():
        return word.upper()
    if model[:1].isupper():
        return word[:1].upper() + word[1:]
    return word


class Words:
    """The interface the keyboard uses."""

    def __init__(self, store=None):
        self.lex = {l: Lexicon(l) for l in ("en", "es")}
        self.store = store
        self.learned = {}
        self.pending = {}
        if store and os.path.exists(store):
            try:
                with open(store, encoding="utf-8") as f:
                    self.learned = {str(k): int(v) for k, v in json.load(f).items()}
            except (ValueError, OSError, AttributeError):
                pass

    def known(self, w):
        return w.lower() in self.learned or any(l.known(w) for l in self.lex.values())

    def correction(self, word, lang):
        """The replacement to make when the word is finished, or None."""
        lw = word.lower()
        if lw in self.learned or not all(c.isalpha() or c == "'" for c in word):
            return None
        fixed = ALWAYS[lang].get(lw)
        if fixed:
            return match_case(word, fixed) if len(word) > 1 else fixed
        if len(word) < 3 or word[1:] != word[1:].lower():
            return None
        lex = self.lex[lang]
        elsewhere = False
        if self.known(word):
            # "manana" is in the English dictionary, but in Spanish it is "mañana".
            if lex.known(word) or lang == "en":
                return None
            elsewhere = True
        ranked = lex.candidates(lw, self.learned)
        if not ranked:
            return None
        best, score = ranked[0]
        gap = score - (ranked[1][1] if len(ranked) > 1 else -9)
        accents = fold(best).replace("ñ", "n") == fold(lw).replace("ñ", "n")
        common = best in lex.score or best in self.learned
        if elsewhere and not (accents and common):
            return None
        if accents:
            ok = common or gap >= 0.3 or len(ranked) == 1
        elif not lex.complete:
            ok = common and score >= 2.5          # no dictionary: be careful
        elif len(word) == 3:
            ok = common and score >= 4.2
        else:
            ok = common and score >= 0.5 or (gap >= 1.0 and word == lw)   # names stay
        return match_case(word, best) if ok else None

    def suggestions(self, word, lang, limit=3):
        """(chips, correction): the correction, if any, is one of the chips."""
        if not word:
            return [], None
        fix = self.correction(word, lang)
        lex = self.lex[lang]
        out = [fix] if fix else []

        def add(w):
            w = match_case(word, w)
            if w not in out and w != word and len(out) < limit:
                out.append(w)
        for w in lex.complete_prefix(word, self.learned, limit):
            add(w)
        if fix and len(fix) < len(word) and len(out) > 1:
            out[0], out[1] = out[1], out[0]     # still typing: finishing the word comes first
        if len(out) < limit and len(word) > 2 and not self.known(word):
            for w, _ in lex.candidates(word.lower(), self.learned)[:limit]:
                add(w)
        return out, fix

    def used(self, word, keep=False):
        """Remember unusual words: at once if insisted on, else the second time."""
        lw = word.lower()
        if len(lw) < 3 or not lw.isalpha():
            return
        if lw in self.learned:
            self.learned[lw] += 1
        elif not self.known(word):
            self.pending[lw] = self.pending.get(lw, 0) + 1
            if not keep and self.pending[lw] < 2:
                return
            self.learned[lw] = self.pending.pop(lw)
        else:
            return
        self.save()

    def save(self):
        if not self.store:
            return
        os.makedirs(os.path.dirname(self.store), exist_ok=True)
        top = dict(sorted(self.learned.items(), key=lambda kv: -kv[1])[:3000])
        tmp = self.store + ".tmp"
        with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
            json.dump(top, f, ensure_ascii=False)
        os.replace(tmp, self.store)
