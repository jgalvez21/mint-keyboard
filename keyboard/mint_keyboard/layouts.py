"""What is on each page of the keyboard.  A row is a list of (key, width)."""

ALTS = {
    "a": "áàäâãå", "e": "éèëê", "i": "íìïî", "o": "óòöôõ", "u": "úüùû", "n": "ñ", "c": "ç", "s": "ßš", "y": "ýÿ",
    ".": "…·", ",": ";:", "?": "¿", "!": "¡", "-": "–—", "$": "€£¥", "'": "’‘", '"': "“”«»",
}
DIGITS = dict(zip("qwertyuiop", "1234567890"))


def row(chars, w=1):
    return [(c, w) for c in chars]


BOTTOM = [("@lang", 1), (",", .9), ("@space", 3.2), (".", .9), ("@left", .75), ("@right", .75), ("@enter", 1.25)]


def pages(lang):
    middle = [("", .5)] + row("asdfghjkl") + [("", .5)] if lang == "en" else row("asdfghjklñ")
    extra = "¿¡" if lang == "es" else "_="
    return {
        "abc": [row("qwertyuiop"), middle,
                [("@shift", 1.5)] + row("zxcvbnm") + [("@backspace", 1.5)],
                [("@sym", 1.25)] + BOTTOM],
        "sym": [row("1234567890"), row("@#$%&*-+()"),
                [("@sym2", 1.5)] + row("'\"/:!?;") + [("@backspace", 1.5)],
                [("@abc", 1.25)] + BOTTOM],
        "sym2": [row("~`|•√^°ªº€"), row("{}[]<>\\" + extra + "§"),
                 [("@sym", 1.5)] + row("«»¿¡“”…") + [("@backspace", 1.5)],
                 [("@abc", 1.25)] + BOTTOM],
        "edit": [[("@esc", 1), ("@tab", 1), ("@undo", 1), ("@home", 1), ("@up", 1), ("@end", 1), ("@pgup", 1)],
                 [("@ctrl", 1), ("@alt", 1), ("@redo", 1), ("@left", 1), ("@down", 1), ("@right", 1), ("@pgdn", 1)],
                 [("@all", 1), ("@cut", 1), ("@copy", 1), ("@paste", 1), ("@del", 1), ("@backspace", 2)],
                 [("@abc", 1.25), ("@space", 4.5), ("@enter", 1.25)]],
        "settings": [[("@rot:auto", 1), ("@rot:horizontal", 1), ("@rot:vertical", 1)],
                     [("@set:auto_show", 1), ("@set:autocorrect", 1), ("@set:suggestions", 1)],
                     [("@set:capitals", 1), ("@set:hide_on_keys", 1), ("@set:button", 1)],
                     [("@size", 1), ("@forget", 1), ("@quit", 1), ("@abc", 1)]],
    }


ICONS = {"@backspace": "backspace", "@enter": "enter", "@left": "left", "@right": "right", "@up": "up",
         "@down": "down", "@shift": "shift", "@settings": "settings", "@edit": "edit", "@minimize": "minimize"}
LABELS = {
    "en": {"@sym": "123", "@sym2": "#+=", "@abc": "ABC", "@lang": "EN", "@space": "English", "@esc": "Esc",
           "@tab": "Tab", "@ctrl": "Ctrl", "@alt": "Alt", "@home": "Home", "@end": "End", "@pgup": "Page up",
           "@pgdn": "Page down", "@del": "Delete", "@undo": "Undo", "@redo": "Redo", "@all": "Select all",
           "@cut": "Cut", "@copy": "Copy", "@paste": "Paste", "auto_show": "Show by itself",
           "autocorrect": "Autocorrect", "suggestions": "Suggestions", "capitals": "Auto capitals",
           "hide_on_keys": "Stay closed with\na real keyboard", "button": "Floating button",
           "@size": "Size: %s", "sizes": ["small", "medium", "large"], "@forget": "Forget learned\nwords (%d)",
           "@quit": "Close the app", "on": "On", "off": "Off", "back": "Done",
           "rot": "Screen: %s", "auto": "Auto", "horizontal": "Horizontal", "vertical": "Vertical",
           "show": "Open keyboard", "hide": "Hide keyboard", "details": "Copy details for support", "copied": "Copied",
           "title": "Keyboard and screen", "auto_open": "Open the keyboard by itself",
           "waiting": "Waiting, because a physical keyboard is connected: %s"},
    "es": {"@sym": "123", "@sym2": "#+=", "@abc": "ABC", "@lang": "ES", "@space": "Español", "@esc": "Esc",
           "@tab": "Tab", "@ctrl": "Ctrl", "@alt": "Alt", "@home": "Inicio", "@end": "Fin", "@pgup": "Re Pág",
           "@pgdn": "Av Pág", "@del": "Suprimir", "@undo": "Deshacer", "@redo": "Rehacer", "@all": "Todo",
           "@cut": "Cortar", "@copy": "Copiar", "@paste": "Pegar", "auto_show": "Mostrar solo",
           "autocorrect": "Autocorrector", "suggestions": "Sugerencias", "capitals": "Mayúsculas\nautomáticas",
           "hide_on_keys": "No abrir con\nun teclado físico", "button": "Botón flotante",
           "@size": "Tamaño: %s", "sizes": ["pequeño", "mediano", "grande"], "@forget": "Olvidar palabras\naprendidas (%d)",
           "@quit": "Cerrar la app", "on": "Sí", "off": "No", "back": "Listo",
           "rot": "Pantalla: %s", "auto": "Auto", "horizontal": "Horizontal", "vertical": "Vertical",
           "show": "Abrir teclado", "hide": "Ocultar teclado", "details": "Copiar detalles para soporte",
           "copied": "Copiado", "title": "Teclado y pantalla",
           "auto_open": "Abrir el teclado solo", "waiting": "En espera, porque hay un teclado físico conectado: %s"},
}
SHORTCUTS = {"@undo": "z", "@redo": "y", "@all": "a", "@cut": "x", "@copy": "c", "@paste": "v"}
REPEATS = {"@backspace", "@left", "@right", "@up", "@down", "@del"}
STATUS = {
    "en": {"failed": "The screen could not be turned. Copy the details below for support.",
           "locked": "Locked. Tap the same button again to turn it the other way up.",
           "following": "The screen turns when you turn the PC.",
           "waiting": "Waiting for the rotation sensor.",
           "no_sensor": "No rotation sensor found, so the screen can't turn by itself. "
                        "Horizontal and Vertical still work."},
    "es": {"failed": "No se pudo girar la pantalla. Copia los detalles para soporte.",
           "locked": "Fija. Toca el mismo botón otra vez para girarla al revés.",
           "following": "La pantalla gira cuando giras el PC.",
           "waiting": "Esperando al sensor de rotación.",
           "no_sensor": "No se encontró el sensor de rotación, así que la pantalla no gira sola. "
                        "Horizontal y Vertical sí funcionan."},
}
