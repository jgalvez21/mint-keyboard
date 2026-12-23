"""Notices taps, clicks and presses on a real keyboard anywhere on the screen."""
import ctypes

from gi.repository import GLib

from .xkeys import I, P, UL, X

RAW_KEY, RAW_BUTTON, RAW_TOUCH, RAW_TOUCH_END = 13, 15, 22, 24


class Cookie(ctypes.Structure):
    _fields_ = [("type", I), ("serial", UL), ("send_event", I), ("display", P), ("extension", I),
                ("evtype", I), ("cookie", ctypes.c_uint), ("data", P)]


class RawEvent(ctypes.Structure):
    _fields_ = [("type", I), ("serial", UL), ("send_event", I), ("display", P), ("extension", I),
                ("evtype", I), ("time", UL), ("deviceid", I), ("sourceid", I), ("detail", I)]


class Mask(ctypes.Structure):
    _fields_ = [("deviceid", I), ("mask_len", I), ("mask", P)]


class Device(ctypes.Structure):
    _fields_ = [("deviceid", I), ("name", ctypes.c_char_p), ("use", I), ("attachment", I),
                ("enabled", I), ("num_classes", I), ("classes", P)]


class RawInput:
    """callback(kind, keycode) with kind "key", "button", "touch" or "touch-end"."""

    def __init__(self, callback):
        self.callback = callback
        self.ok = False
        try:
            self.xi = xi = ctypes.CDLL("libXi.so.6")
        except OSError:
            return
        for f, res, args in [
            (xi.XIQueryVersion, I, [P, P, P]), (xi.XISelectEvents, I, [P, UL, P, I]),
            (xi.XIQueryDevice, ctypes.POINTER(Device), [P, I, P]), (xi.XIFreeDeviceInfo, None, [P]),
            (X.XQueryExtension, I, [P, ctypes.c_char_p, P, P, P]), (X.XNextEvent, I, [P, P]),
            (X.XGetEventData, I, [P, P]), (X.XFreeEventData, None, [P, P]), (X.XPending, I, [P]),
            (X.XConnectionNumber, I, [P]),
        ]:
            f.restype, f.argtypes = res, args
        self.d = X.XOpenDisplay(None)
        op, ev, er, major, minor = I(), I(), I(), I(2), I(2)
        if not self.d or not X.XQueryExtension(self.d, b"XInputExtension", *map(ctypes.byref, (op, ev, er))):
            return
        if xi.XIQueryVersion(self.d, ctypes.byref(major), ctypes.byref(minor)):
            return
        bits = (ctypes.c_ubyte * 4)()
        for e in (RAW_KEY, RAW_BUTTON, RAW_TOUCH, RAW_TOUCH_END):
            bits[e >> 3] |= 1 << (e & 7)
        mask = Mask(1, 4, ctypes.cast(bits, P))
        xi.XISelectEvents(self.d, X.XDefaultRootWindow(self.d), ctypes.byref(mask), 1)
        X.XFlush(self.d)
        self.fake = self._fake_devices()
        self.buf = (ctypes.c_long * 24)()
        GLib.io_add_watch(X.XConnectionNumber(self.d), GLib.PRIORITY_DEFAULT, GLib.IO_IN, self._read)
        self.ok = True

    def _fake_devices(self):
        n = I()
        devs = self.xi.XIQueryDevice(self.d, 0, ctypes.byref(n))
        ids = {devs[i].deviceid for i in range(n.value) if b"XTEST" in (devs[i].name or b"")}
        self.xi.XIFreeDeviceInfo(devs)
        return ids

    def _read(self, *_):
        kinds = []
        while X.XPending(self.d):
            X.XNextEvent(self.d, self.buf)
            c = ctypes.cast(self.buf, ctypes.POINTER(Cookie)).contents
            if c.type != 35 or not X.XGetEventData(self.d, self.buf):
                continue
            raw = ctypes.cast(c.data, ctypes.POINTER(RawEvent)).contents
            source, detail = raw.sourceid, raw.detail
            kind = {RAW_KEY: "key", RAW_BUTTON: "button", RAW_TOUCH: "touch", RAW_TOUCH_END: "touch-end"}.get(c.evtype)
            X.XFreeEventData(self.d, self.buf)
            if kind == "key" and source in self.fake:
                continue            # typed by this keyboard, not by a person
            if kind and (kind, detail) not in kinds:
                kinds.append((kind, detail))
        for kind, detail in kinds:
            self.callback(kind, detail)
        return True
