import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from mint_keyboard.typer import Typer  # noqa: E402
from mint_keyboard.words import Words, distance2  # noqa: E402

W = Words()


class Screen:
    """Stands in for a program's text box."""
    def __init__(self):
        self.s = ""

    def text(self, t, mods=()):
        self.s += t

    def press(self, name, times=1, mods=()):
        for _ in range(times):
            self.s = self.s[:-1] if name == "backspace" else self.s + {"enter": "\n", "tab": "\t"}[name]


def typed(text, lang, **kw):
    t = Typer(Screen(), Words(), lang)
    for k, v in kw.items():
        setattr(t, k, v)
    for c in text:
        t.char(c)
    return t


class Correcting(unittest.TestCase):
    def fixes(self, lang, pairs):
        for bad, good in pairs.items():
            with self.subTest(bad):
                self.assertEqual(W.correction(bad, lang), good)

    def test_english(self):
        self.fixes("en", {"teh": "the", "hte": "the", "recieve": "receive", "wrold": "world", "i": "I",
                          "dont": "don't", "Thier": "Their", "tommorow": "tomorrow", "definately": "definitely"})

    def test_spanish(self):
        self.fixes("es", {"cancion": "canción", "manana": "mañana", "espanol": "español", "qeu": "que",
                          "Miercoles": "Miércoles", "telefono": "teléfono", "gracais": "gracias"})

    def test_left_alone(self):
        for lang, ws in {"en": "hello José xfce kubectl gracias mañana NASA iPhone Linux", "es": "hola hello the está esta kubectl"}.items():
            for w in ws.split():
                with self.subTest(w, lang=lang):
                    self.assertIsNone(W.correction(w, lang))

    def test_completion_ignores_accents(self):
        self.assertIn("canción", W.suggestions("canc", "es")[0])

    def test_distance(self):
        self.assertTrue(distance2("tommorow", "tomorrow"))
        self.assertFalse(distance2("keyboard", "tomorrow"))


class SpanishDictionary(unittest.TestCase):
    """The Spanish dictionary that Mint installs uses an older text encoding."""
    def test_latin1_dictionary(self):
        from mint_keyboard import words
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "es_ES.aff"), "w", encoding="latin-1") as f:
                f.write("SET ISO8859-1\nTRY aeroinsctldumpbgfvhzóíjáqéñxyúükwAEROINSCTLDUMPBGFVHZÓÍJÁQÉÑXYÚÜKW\nSFX S Y 1\nSFX S 0 s .\n")
            with open(os.path.join(d, "es_ES.dic"), "w", encoding="latin-1") as f:
                f.write("5\nmurciélago/S\ncigüeña/S\nhola\nzapato/S\ncanción\n")
            old, words.DICT_DIRS = words.DICT_DIRS, [d]
            try:
                lex = words.Lexicon("es")
            finally:
                words.DICT_DIRS = old
            self.assertTrue(lex.complete)
            self.assertTrue(lex.known("murciélagos") and lex.known("Cigüeña"))
            w = Words()
            w.lex["es"] = lex
            self.assertEqual(w.correction("murcielago", "es"), "murciélago")
            self.assertEqual(w.correction("ciguena", "es"), None)       # two accents, rare word: left alone
            self.assertIn("cigüeña", w.suggestions("cigu", "es")[0])


class Typing(unittest.TestCase):
    def test_sentence(self):
        self.assertEqual(typed("teh wrold is ok. ", "en").keys.s, "the world is ok. ")
        self.assertEqual(typed("la cancion, manana ", "es").keys.s, "la canción, mañana ")

    def test_undo_restores_and_learns(self):
        t = typed("wrold ", "en")
        self.assertEqual(t.chips(), [("↶ wrold", "undo", False)])
        t.undo_fix()
        self.assertEqual(t.keys.s, "wrold ")
        for c in "wrold ":
            t.char(c)
        self.assertEqual(t.keys.s, "wrold wrold ")

    def test_password_and_terminal_untouched(self):
        for kind in ("password", "terminal"):
            t = typed("teh ", "en", kind=kind)
            self.assertEqual((t.keys.s, t.chips(), t.word), ("teh ", [], ""))

    def test_off_switch(self):
        self.assertEqual(typed("teh ", "en", autocorrect=False).keys.s, "teh ")

    def test_pick_then_comma(self):
        t = typed("keyb", "en")
        t.pick("keyboard")
        t.char(",")
        self.assertEqual(t.keys.s, "keyboard,")

    def test_after_moving_the_cursor(self):
        t = typed("te", "en")
        t.reset()
        for c in "h ":
            t.char(c)
        self.assertEqual(t.keys.s, "teh ")

    def test_capital_after_sentence(self):
        self.assertTrue(typed("ok. ", "en").wants_capital)
        self.assertFalse(typed("ok.", "en").wants_capital)
        self.assertFalse(typed("ok, ", "en").wants_capital)

    def test_code_like_words(self):
        self.assertEqual(typed("abc1teh ", "en").keys.s, "abc1teh ")


class Memory(unittest.TestCase):
    def test_learned_words_survive(self):
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, "x", "words.json")
            a = Words(f)
            a.used("xfcepanel")
            self.assertFalse(a.known("xfcepanel"))
            a.used("xfcepanel")
            b = Words(f)
            self.assertTrue(b.known("xfcepanel"))
            self.assertEqual(os.stat(f).st_mode & 0o777, 0o600)
            self.assertIn("xfcepanel", b.suggestions("xfce", "en")[0])


if __name__ == "__main__":
    unittest.main()
