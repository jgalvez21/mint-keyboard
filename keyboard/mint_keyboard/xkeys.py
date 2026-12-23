"""Typing into other programs through the X server (XTEST)."""
import ctypes
import time

X = ctypes.CDLL("libX11.so.6")
T = ctypes.CDLL("libXtst.so.6")
P, UL, I, U = ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_uint
for f, res, args in [
    (X.XOpenDisplay, P, [ctypes.c_char_p]), (X.XDisplayKeycodes, I, [P, P, P]),
    (X.XGetKeyboardMapping, ctypes.POINTER(UL), [P, ctypes.c_ubyte, I, P]),
    (X.XChangeKeyboardMapping, I, [P, I, I, ctypes.POINTER(UL), I]), (X.XFree, I, [P]),
    (X.XSync, I, [P, I]), (X.XFlush, I, [P]), (X.XkbGetState, I, [P, U, P]),
    (X.XStringToKeysym, UL, [ctypes.c_char_p]), (X.XInternAtom, UL, [P, ctypes.c_char_p, I]),
    (X.XChangeProperty, I, [P, UL, UL, UL, I, I, P, I]), (X.XDefaultRootWindow, UL, [P]),
    (X.XQueryPointer, I, [P, UL] + [P] * 7), (X.XGetGeometry, I, [P, UL] + [P] * 7), (X.XTranslateCoordinates, I, [P, UL, UL, I, I, P, P, P]),
    (X.XGetWindowProperty, I, [P, UL, UL, ctypes.c_long, ctypes.c_long, I, UL] + [P] * 5),
    (T.XTestFakeKeyEvent, I, [P, U, I, UL]),
]:
    f.restype, f.argtypes = res, args

_HANDLER = ctypes.CFUNCTYPE(I, P, P)(lambda d, e: 0)
X.XSetErrorHandler.argtypes, X.XSetErrorHandler.restype = [P], P


def ignore_x_errors():
    X.XSetErrorHandler(ctypes.cast(_HANDLER, P))


NAMES = {"backspace": "BackSpace", "enter": "Return", "tab": "Tab", "esc": "Escape", "left": "Left",
         "right": "Right", "up": "Up", "down": "Down", "home": "Home", "end": "End", "pgup": "Prior",
         "pgdn": "Next", "del": "Delete", "shift": "Shift_L", "ctrl": "Control_L", "alt": "Alt_L", "space": "space"}
# Pairs placed on unused keycodes at start, so accents need no delay.
PAIRS = ["ñÑ", "áÁ", "éÉ", "íÍ", "óÓ", "úÚ", "üÜ", "¿¿", "¡¡"]


class XkbState(ctypes.Structure):
    _fields_ = [("group", ctypes.c_ubyte), ("locked_group", ctypes.c_ubyte), ("base_group", ctypes.c_ushort),
                ("latched_group", ctypes.c_ushort), ("mods", ctypes.c_ubyte), ("base_mods", ctypes.c_ubyte),
                ("latched_mods", ctypes.c_ubyte), ("locked_mods", ctypes.c_ubyte), ("rest", ctypes.c_ubyte * 16)]


def keysym(char):
    cp = ord(char)
    if char == "€":
        return 0x20AC
    return cp if cp < 0x100 else 0x01000000 + cp


class Keys:
    def __init__(self):
        self.d = X.XOpenDisplay(None)
        if not self.d:
            raise RuntimeError("no X display")
        self.root = X.XDefaultRootWindow(self.d)
        lo, hi = I(), I()
        X.XDisplayKeycodes(self.d, ctypes.byref(lo), ctypes.byref(hi))
        self.lo, self.hi = lo.value, hi.value
        self.mine = {}          # keycode -> (keysym, keysym)
        self.order = []
        self.refresh()
        for a, b in PAIRS:
            if keysym(a) not in self.where:
                self._borrow(keysym(a), keysym(b))
        X.XSync(self.d, 0)
        self.refresh()

    def refresh(self):
        """Read the current layout again (it can change at any time)."""
        per = I()
        n = self.hi - self.lo + 1
        m = X.XGetKeyboardMapping(self.d, self.lo, n, ctypes.byref(per))
        per = per.value
        st = XkbState()
        X.XkbGetState(self.d, 0x100, ctypes.byref(st))
        self.where, self.free, self.named = {}, [], {}
        for i in range(n):
            code, syms = self.lo + i, [m[i * per + j] for j in range(per)]
            if not any(syms):
                self.free.append(code)
                continue
            base = 2 if st.group == 1 and per >= 4 and syms[2] and code not in self.mine else 0
            low, up = syms[base], syms[base + 1] if per > 1 else 0
            if low:
                self.where.setdefault(low, (code, False))
                self.named.setdefault(low, code)
            if up and up != low:
                self.where.setdefault(up, (code, True))
            elif low and not up and low < 0x100 and chr(low).isalpha() and chr(low).upper() != chr(low):
                self.where.setdefault(ord(chr(low).upper()), (code, True))
        X.XFree(m)
        # Another program may have reset the layout and dropped our characters.
        self.mine = {c: s for c, s in self.mine.items() if c not in self.free}
        self.order = [c for c in self.order if c in self.mine]

    def _borrow(self, a, b):
        if self.free:
            code = self.free.pop()
        elif self.order:
            code = self.order.pop(0)
            for s in self.mine.pop(code):
                self.where.pop(s, None)
        else:
            return None
        X.XChangeKeyboardMapping(self.d, code, 2, (UL * 2)(a, b), 1)
        self.mine[code] = (a, b)
        self.order.append(code)
        self.where[a] = (code, False)
        if b != a:
            self.where[b] = (code, True)
        return code

    def _key(self, code, down):
        T.XTestFakeKeyEvent(self.d, code, 1 if down else 0, 0)

    def _tap(self, code, shift=False, mods=()):
        held = [self.named.get(X.XStringToKeysym(NAMES[m].encode())) for m in mods]
        if shift:
            held.append(self.named.get(X.XStringToKeysym(b"Shift_L")))
        held = [h for h in held if h]
        for h in held:
            self._key(h, True)
        self._key(code, True)
        self._key(code, False)
        for h in reversed(held):
            self._key(h, False)

    def text(self, s, mods=()):
        st = XkbState()
        X.XkbGetState(self.d, 0x100, ctypes.byref(st))
        caps = bool(st.locked_mods & 2)
        for c in s:
            sym = X.XStringToKeysym(b"Return") if c == "\n" else keysym(c)
            at = self.where.get(sym)
            if at is None:
                if self._borrow(sym, sym) is None:
                    continue
                X.XSync(self.d, 0)
                time.sleep(0.04)        # let programs read the new layout
                at = self.where[sym]
            code, shift = at
            if caps and c.isalpha():
                shift = not shift
            self._tap(code, shift and not (mods and c.isalpha()), mods)
        X.XFlush(self.d)

    def press(self, name, times=1, mods=()):
        code = self.named.get(X.XStringToKeysym(NAMES[name].encode()))
        if code:
            for _ in range(times):
                self._tap(code, False, mods)
            X.XFlush(self.d)

    def pointer(self):
        r, c, x, y, wx, wy, m = UL(), UL(), I(), I(), I(), I(), U()
        X.XQueryPointer(self.d, self.root, *(ctypes.byref(v) for v in (r, c, x, y, wx, wy, m)))
        return x.value, y.value

    def is_typing_key(self, code):
        """False for volume, brightness and similar buttons on the tablet itself."""
        low = next((s for s, c in self.named.items() if c == code), 0)
        return 0 < low < 0x10000000

    def _longs(self, win, name):
        t, fmt, n, left, data = UL(), I(), UL(), UL(), ctypes.POINTER(UL)()
        X.XGetWindowProperty(self.d, win, X.XInternAtom(self.d, name, 0), 0, 64, 0, 0,
                             *(ctypes.byref(v) for v in (t, fmt, n, left, data)))
        out = [data[i] for i in range(n.value)] if data and fmt.value == 32 else []
        if data:
            X.XFree(data)
        return out

    def fullscreen_active(self):
        win = self._longs(self.root, b"_NET_ACTIVE_WINDOW")
        return bool(win and win[0] and X.XInternAtom(self.d, b"_NET_WM_STATE_FULLSCREEN", 0)
                    in self._longs(win[0], b"_NET_WM_STATE"))

    def panel_height(self, own, x0, x1, bottom, root_h):
        """Room taken by the desktop's panel at the bottom of this screen (pixels)."""
        dock, tall = X.XInternAtom(self.d, b"_NET_WM_WINDOW_TYPE_DOCK", 0), 0
        for win in self._longs(self.root, b"_NET_CLIENT_LIST"):
            if win in own:
                continue
            s = self._longs(win, b"_NET_WM_STRUT_PARTIAL")
            if len(s) == 12 and s[3] and s[10] < x1 and s[11] >= x0:
                tall = max(tall, s[3] - (root_h - bottom))
            elif dock in self._longs(win, b"_NET_WM_WINDOW_TYPE"):      # a panel that reserves nothing
                r, x, y, w, h, b, dep, c = UL(), I(), I(), U(), U(), U(), U(), UL()
                if X.XGetGeometry(self.d, win, *(ctypes.byref(v) for v in (r, x, y, w, h, b, dep))):
                    X.XTranslateCoordinates(self.d, win, self.root, 0, 0, ctypes.byref(x), ctypes.byref(y), ctypes.byref(c))
                    if x.value < x1 and x.value + w.value > x0 and abs(y.value + h.value - bottom) <= 8 \
                            and w.value > 3 * h.value:
                        tall = max(tall, bottom - y.value)
        return tall if 0 < tall < bottom / 4 else 0

    def reserve_bottom(self, xid, height, x0, x1):
        """Ask the window manager to keep windows above the keyboard."""
        card = X.XInternAtom(self.d, b"CARDINAL", 0)
        full = (UL * 12)(0, 0, 0, height, 0, 0, 0, 0, 0, 0, x0, max(x0, x1 - 1))
        for name, n in ((b"_NET_WM_STRUT_PARTIAL", 12), (b"_NET_WM_STRUT", 4)):
            X.XChangeProperty(self.d, xid, X.XInternAtom(self.d, name, 0), card, 32, 0, full, n)
        X.XFlush(self.d)

    def close(self):
        for code in self.mine:
            X.XChangeKeyboardMapping(self.d, code, 2, (UL * 2)(0, 0), 1)
        X.XSync(self.d, 0)
