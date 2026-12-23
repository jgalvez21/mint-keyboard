"""The keyboard window, the floating button and the rules for showing them."""
import json
import os
import signal
import sys
import time

os.environ["GDK_BACKEND"] = "x11"
os.environ["NO_AT_BRIDGE"] = "1"        # the keyboard itself is not a text box to report

import gi  # noqa: E402

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkX11", "3.0")
from gi.repository import Gdk, GdkX11, Gio, GLib, Gtk  # noqa: E402,F401

from . import theme  # noqa: E402
from . import keyboards  # noqa: E402
from .focus import FocusWatcher, enable_accessibility, in_menu  # noqa: E402
from .layouts import ALTS, DIGITS, ICONS, LABELS, REPEATS, SHORTCUTS, STATUS, pages  # noqa: E402
from .rawinput import RawInput  # noqa: E402
from .rotation import Rotation  # noqa: E402
from .typer import Typer  # noqa: E402
from .words import Words  # noqa: E402
from .xkeys import Keys, ignore_x_errors  # noqa: E402

APP_ID = "io.github.jgalvez21.MintKeyboard"
CONFIG = os.path.join(GLib.get_user_config_dir(), "mint-keyboard", "config.json")
LEARNED = os.path.join(GLib.get_user_data_dir(), "mint-keyboard", "words.json")
ICON_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icons")
SLIDE_IN, SLIDE_OUT = .24, .17        # seconds the keyboard takes to rise and to drop
DEFAULTS = {"lang": "en", "auto_show": True, "autocorrect": True, "suggestions": True, "capitals": True,
            "hide_on_keys": True, "button": True, "size": 1, "button_at": [0.965, 0.80]}
SIZES = [(.32, .235), (.38, .28), (.45, .33)]       # share of the height: horizontal, vertical
LONG_PRESS, REPEAT_AFTER, REPEAT_EVERY = 330, 380, 45
TAP_TIME, TAP_MOVE = .5, 12         # a touch longer (s) or further (scaled pixels) than this is a scroll, not a tap
DRIFT = .2                          # how far, in key heights, a finger may slip off a key and still mean it


def icon(name, size):
    img = Gtk.Image.new_from_gicon(
        Gio.FileIcon.new(Gio.File.new_for_path(os.path.join(ICON_DIR, name + "-symbolic.svg"))), Gtk.IconSize.BUTTON)
    img.set_pixel_size(size)
    return img


class Key:
    def __init__(self, name, widget, box):
        self.name, self.widget, self.box = name, widget, box

    def mark(self, cls, on):
        ctx = self.widget.get_style_context()
        (ctx.add_class if on else ctx.remove_class)(cls)


class Press:
    """One finger (or the mouse) on the keyboard."""
    def __init__(self, key, x, y):
        self.key, self.x, self.y = key, x, y
        self.timer = 0
        self.done = False           # already typed
        self.popup = None           # [Key, ...] while choosing an accent
        self.choice = None

    def stop(self):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0


class Board(Gtk.Window):
    def __init__(self, app):
        super().__init__(type=Gtk.WindowType.TOPLEVEL, title="Mint Keyboard")
        self.app = app
        self.get_style_context().add_class("mk-board")
        self.set_accept_focus(False)
        self.set_focus_on_map(False)
        self.set_decorated(False)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_keep_above(True)
        self.stick()
        self.set_type_hint(Gdk.WindowTypeHint.DOCK)
        self.set_resizable(False)
        self.page, self.shift, self.mods = "abc", 0, set()     # shift: 0 off, 1 once, 2 locked
        self.last_shift = 0.0
        self.last_touch = 0.0
        self.presses, self.built, self.chips = {}, {}, []
        self.outer = Gtk.Fixed()
        self.add(self.outer)
        self.stack = None
        self.add_events(Gdk.EventMask.TOUCH_MASK | Gdk.EventMask.BUTTON_PRESS_MASK
                        | Gdk.EventMask.BUTTON_RELEASE_MASK | Gdk.EventMask.BUTTON_MOTION_MASK)
        self.connect("touch-event", self._touch)
        self.connect("button-press-event", self._mouse)
        self.connect("button-release-event", self._mouse)
        self.connect("motion-notify-event", self._mouse)
        self.connect("delete-event", lambda *_: self.app.minimize() or True)
        self.painted = False
        self.connect_after("draw", self._painted)

    def _painted(self, *_):
        self.painted = True
        return False

    # ---- building -------------------------------------------------------
    def rebuild(self):
        """Lay everything out for the current screen shape."""
        self.cancel_all()
        g = self.app.screen_area()
        share = SIZES[self.app.conf["size"]][0 if g.width >= g.height else 1]
        self.w, self.h = g.width, round(g.height * share)
        self.gap = max(4, round(min(self.w / 10, self.h / 5) * .07))
        self.bar_h = round(self.h * .15)
        self.key_h = (self.h - self.bar_h - self.gap) / 4
        self.app.restyle(self.key_h)
        for c in self.outer.get_children():
            c.destroy()
        self.outer.set_size_request(self.w, self.h)
        self.built, self.chips = {}, []
        self.tools = []
        t = max(self.bar_h * 1.25, 48)
        for name, x in (("@edit", self.gap), ("@settings", self.gap + t), ("@minimize", self.w - t * 1.4 - self.gap)):
            w = t * 1.4 if name == "@minimize" else t
            self.tools.append(self._key(self.outer, name, (x, 2, w - self.gap, self.bar_h - 2), "mk-tool"))
        self.chip_area = (self.gap + 2 * t, self.w - t * 1.4 - 2 * self.gap)
        self.holder = Gtk.Fixed()
        self.outer.put(self.holder, 0, 0)
        self.outer.show_all()
        self.show_page(self.page)
        self.resize(self.w, self.h)

    def _key(self, parent, name, box, *classes):
        x, y, w, h = (round(v) for v in box)
        if name in ICONS:
            wid = icon(ICONS[name], round(min(self.key_h * .36, h * .62)))
        else:
            wid = Gtk.Label(label=self._label(name))
            wid.set_justify(Gtk.Justification.CENTER)
            wid.set_ellipsize(3 if classes and classes[0] == "mk-chip" else 0)
        wid.set_size_request(w, h)
        for c in classes:
            wid.get_style_context().add_class(c)
        parent.put(wid, x, y)
        return Key(name, wid, (x, y, w, h))

    def _label(self, name):
        text, conf = LABELS[self.app.conf["lang"]], self.app.conf
        if name.startswith("@set:"):
            return text[name[5:]] + "\n" + text["on" if conf[name[5:]] else "off"]
        if name.startswith("@rot:"):
            return text["rot"] % text[name[5:]]
        if name == "@size":
            return text["@size"] % text["sizes"][conf["size"]]
        if name == "@forget":
            return text["@forget"] % len(self.app.words.learned)
        if name == "@abc" and self.page == "settings":
            return text["back"]
        if name.startswith("@") and len(name) > 1:
            return text[name]
        return name.upper() if self.shift and name != "ß" else name

    def _build_page(self, page):
        fixed, keys = Gtk.Fixed(), []
        for r, line in enumerate(pages(self.app.conf["lang"])[page]):
            unit = (self.w - self.gap) / sum(w for _, w in line)
            x, y = self.gap / 2, self.bar_h + r * self.key_h
            for name, w in line:
                if name:
                    box = (x + self.gap / 2, y + self.gap / 2, w * unit - self.gap, self.key_h - self.gap)
                    classes = ["mk-key"]
                    if name == "@space":
                        classes.append("mk-space")
                    elif name.startswith("@set:"):
                        classes.append("mk-small")
                        if self.app.conf[name[5:]]:
                            classes.append("mk-on")
                    elif name.startswith("@rot:"):
                        classes.append("mk-small")
                        if self.app.rotation.mode == name[5:]:
                            classes.append("mk-on")
                    elif name == "@enter":
                        classes += ["mk-special", "mk-accent"]
                    elif len(name) > 1:
                        classes.append("mk-small" if page in ("settings", "edit") else "mk-special")
                    keys.append(self._key(fixed, name, box, *classes))
                    if page == "abc" and name in DIGITS:
                        hint = Gtk.Label(label=DIGITS[name])
                        hint.get_style_context().add_class("mk-hint")
                        hint.set_size_request(round(self.key_h * .3), -1)
                        fixed.put(hint, round(box[0] + box[2] - self.key_h * .32), round(box[1] + self.gap * .4))
                x += w * unit
        fixed.show_all()
        return fixed, keys

    def show_page(self, page):
        self.page = page
        if page == "settings":
            self.built.pop(page, None)
        if page not in self.built:
            self.built[page] = self._build_page(page)
        for c in self.holder.get_children():
            self.holder.remove(c)
        self.holder.put(self.built[page][0], 0, 0)
        self.keys = self.built[page][1]
        self.refresh_labels()

    def refresh_labels(self):
        for k in self.keys:
            if k.name == "@shift":
                img = icon(["shift", "shift-on", "caps"][self.shift], round(self.key_h * .36))
                k.widget.set_from_gicon(img.get_gicon()[0], Gtk.IconSize.BUTTON)
                k.mark("mk-on", self.shift > 0)
            elif k.name in ("@ctrl", "@alt"):
                k.mark("mk-on", k.name[1:] in self.mods)
            elif len(k.name) == 1:
                label = self._label(k.name)
                if k.widget.get_text() != label:
                    k.widget.set_text(label)
        self.refresh_chips()

    def refresh_chips(self):
        items = self.app.typer.chips()
        old = [(k.widget.get_text(), k.name) for k in self.chips]
        x0, x1 = self.chip_area
        if [(a, b) for a, b, _ in items] != old:
            for k in self.chips:
                k.widget.destroy()
            self.chips = []
            w = (x1 - x0) / max(3, len(items))
            for i, (label, action, _) in enumerate(items):
                k = self._key(self.outer, " ", (x0 + i * w, 3, w - self.gap, self.bar_h - 4), "mk-chip")
                k.name = action
                k.widget.set_text(label)
                k.widget.show()
                self.chips.append(k)
        for k, (_, _, best) in zip(self.chips, items):
            k.mark("mk-best", best)

    # ---- fingers --------------------------------------------------------
    def find(self, x, y):
        for k in self.tools + self.chips:
            bx, by, bw, bh = k.box
            if bx <= x < bx + bw and by - 4 <= y < by + bh:
                return k
        if y < self.bar_h:
            return None
        # The gaps between keys count for the nearest key.
        best, dist = None, self.key_h * .75
        for k in self.keys:
            bx, by, bw, bh = k.box
            d = max(bx - x, 0, x - bx - bw) + max(by - y, 0, y - by - bh)
            if d < dist:
                best, dist = k, d
        return best

    def _touch(self, _w, e):
        self.last_touch = time.monotonic()
        t, seq = e.type, hash(e.touch.sequence)
        if t == Gdk.EventType.TOUCH_BEGIN:
            self.finger_down(seq, e.touch.x, e.touch.y)
        else:
            if seq not in self.presses and self.presses:
                seq = min(self.presses, key=lambda s: abs(self.presses[s].x - e.touch.x))
            if t == Gdk.EventType.TOUCH_UPDATE:
                self.finger_move(seq, e.touch.x, e.touch.y)
            elif t == Gdk.EventType.TOUCH_END:
                self.finger_up(seq)
            else:
                self.cancel(seq)
        return True

    def _mouse(self, _w, e):
        if time.monotonic() - self.last_touch < .6:
            return True             # the same touch, reported again as a mouse
        if e.type == Gdk.EventType.BUTTON_PRESS and e.button == 1:
            self.finger_down("mouse", e.x, e.y)
        elif e.type == Gdk.EventType.MOTION_NOTIFY:
            self.finger_move("mouse", e.x, e.y)
        elif e.type == Gdk.EventType.BUTTON_RELEASE and e.button == 1:
            self.finger_up("mouse")
        return True

    def finger_down(self, seq, x, y):
        self.cancel(seq)
        if not self.app.visible:                # sliding away
            return
        for other in list(self.presses):        # fast typing: finish the earlier key first
            if not self.presses[other].popup:
                self.commit(self.presses[other])
        key = self.find(x, y)
        if not key:
            return
        p = self.presses[seq] = Press(key, x, y)
        key.mark("mk-pressed", True)
        if key.name in REPEATS:
            self.commit(p)
            p.timer = GLib.timeout_add(REPEAT_AFTER, self._start_repeat, p)
        elif len(key.name) == 1 and self.alternates(key.name):
            p.timer = GLib.timeout_add(LONG_PRESS, self._open_popup, p)

    def finger_move(self, seq, x, y):
        p = self.presses.get(seq)
        if not p:
            return
        p.x, p.y = x, y
        if p.popup:
            choice = min(p.popup, key=lambda k: abs(k.box[0] + k.box[2] / 2 - x))
            if choice is not p.choice:
                p.choice.mark("mk-chosen", False)
                choice.mark("mk-chosen", True)
                p.choice = choice
        elif not p.done:
            key = self.find(x, y)
            bx, by, bw, bh = p.key.box
            if max(bx - x, 0, x - bx - bw) + max(by - y, 0, y - by - bh) < self.key_h * DRIFT:
                return              # a fingertip rolls a little during a tap
            if key and key is not p.key and len(key.name) == 1 and len(p.key.name) == 1:
                p.stop()
                p.key.mark("mk-pressed", False)
                key.mark("mk-pressed", True)
                p.key = key

    def finger_up(self, seq):
        p = self.presses.pop(seq, None)
        if p:
            self.commit(p)
            self._finish(p)

    def cancel(self, seq):
        p = self.presses.pop(seq, None)
        if p:
            self._finish(p)

    def cancel_all(self):
        for seq in list(self.presses):
            self.cancel(seq)

    def _finish(self, p):
        p.stop()
        p.key.mark("mk-pressed", False)
        for k in p.popup or []:
            k.widget.destroy()
        p.popup = None

    def commit(self, p):
        if p.done:
            return
        p.done = True
        if p.popup:
            self.app.type_char(p.choice.name)
        else:
            self.app.act(p.key.name)

    def _start_repeat(self, p):
        p.timer = GLib.timeout_add(REPEAT_EVERY, lambda: self.app.act(p.key.name) or True)
        return False

    def alternates(self, name):
        base = name.lower()
        alts = ([DIGITS[base]] if base in DIGITS and self.page == "abc" else []) + list(ALTS.get(base, ""))
        if self.app.conf["lang"] == "es" and len(alts) > 1 and base in DIGITS:
            alts[0], alts[1] = alts[1], alts[0]             # Spanish: the accent first
        return [a.upper() if self.shift and a != "ß" and a.isalpha() else a for a in alts]

    def _open_popup(self, p):
        p.timer = 0
        alts = self.alternates(p.key.name)
        bx, by, bw, bh = p.key.box
        w = min(bw, self.key_h * 1.05)
        x = min(max(self.gap, bx + bw / 2 - w / 2), self.w - w * len(alts) - self.gap)
        y = max(0, by - bh - self.gap)
        p.popup = [self._key(self.outer, a, (x + i * w, y, w, bh), "mk-pop") for i, a in enumerate(alts)]
        for a, k in zip(alts, p.popup):
            k.widget.set_text(a)
            k.widget.show()
        p.choice = min(p.popup, key=lambda k: abs(k.box[0] + k.box[2] / 2 - (bx + bw / 2)))
        p.choice.mark("mk-chosen", True)
        return False


class Bubble(Gtk.Window):
    """The small round button that brings the keyboard back."""

    def __init__(self, app):
        super().__init__(type=Gtk.WindowType.TOPLEVEL, title="Mint Keyboard button")
        self.app = app
        visual = self.get_screen().get_rgba_visual()
        if visual:
            self.set_visual(visual)
        self.get_style_context().add_class("mk-float")
        self.set_accept_focus(False)
        self.set_focus_on_map(False)
        self.set_decorated(False)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_keep_above(True)
        self.stick()
        self.set_type_hint(Gdk.WindowTypeHint.DOCK)
        self.set_resizable(False)
        self.set_tooltip_text("Keyboard")
        self.drag = None
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK
                        | Gdk.EventMask.BUTTON_MOTION_MASK)
        self.connect("button-press-event", self._press)
        self.connect("motion-notify-event", self._motion)
        self.connect("button-release-event", self._release)

    def place(self):
        g = self.app.screen_area()
        self.size = max(44, round(min(g.width, g.height) * .055))
        if self.get_child():
            self.get_child().destroy()
        img = icon("keyboard", round(self.size * .55))
        img.set_size_request(self.size, self.size)
        img.get_style_context().add_class("mk-bubble")
        img.show()
        self.add(img)
        self.resize(self.size, self.size)
        fx, fy = self.app.conf["button_at"]
        self.move(g.x + round(fx * (g.width - self.size)), g.y + round(fy * (g.height - self.app.panel_px() - self.size)))

    def _press(self, _w, e):
        x, y = self.get_position()
        self.drag = [e.x_root, e.y_root, x, y, False]

    def _motion(self, _w, e):
        if not self.drag:
            return
        sx, sy, x, y, moved = self.drag
        dx, dy = e.x_root - sx, e.y_root - sy
        if moved or abs(dx) + abs(dy) > 14:
            self.drag[4] = True
            self.move(round(x + dx), round(y + dy))

    def _release(self, _w, e):
        drag, self.drag = self.drag, None
        if not drag:
            return
        if not drag[4]:
            self.app.open(manual=True)
            return
        g = self.app.screen_area()
        spot = [(drag[2] + e.x_root - drag[0] - g.x) / (g.width - self.size),
                (drag[3] + e.y_root - drag[1] - g.y) / (g.height - self.app.panel_px() - self.size)]
        self.app.conf["button_at"] = [min(1.0, max(0.0, v)) for v in spot]
        self.app.save()
        self.place()


class Picker(Gtk.Window):
    """What the icon near the clock opens: screen rotation, and the keyboard."""

    def __init__(self, app):
        super().__init__(resizable=False, skip_taskbar_hint=True,
                         type_hint=Gdk.WindowTypeHint.DIALOG, icon_name="mint-keyboard")
        self.app = app
        self.set_keep_above(True)
        self.connect("delete-event", lambda *_: self.hide() or True)
        self.connect("key-press-event", lambda _w, e: e.keyval == Gdk.KEY_Escape and self.hide())
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14, margin=18)
        row = Gtk.Box(spacing=10, homogeneous=True)
        self.buttons, self.labels = {}, {}
        for mode in ("auto", "horizontal", "vertical"):
            button = self.buttons[mode] = Gtk.Button()
            button.get_style_context().add_class("mk-choice")
            content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            content.add(icon("rotate-" + mode, 48))
            self.labels[mode] = Gtk.Label()
            content.add(self.labels[mode])
            button.add(content)
            button.set_size_request(130, -1)
            button.connect("clicked", lambda _b, m=mode: app.rotation.choose(m))
            row.add(button)
        self.status = Gtk.Label(wrap=True, max_width_chars=44, justify=Gtk.Justification.CENTER)
        self.keyboard = Gtk.Button(label=" ", image=icon("keyboard", 24), always_show_image=True)
        self.keyboard.get_style_context().add_class("mk-choice")
        self.keyboard.connect("clicked", self._keyboard)
        self.copy = Gtk.Button(relief=Gtk.ReliefStyle.NONE, halign=Gtk.Align.CENTER)
        self.copy.connect("clicked", self._copy)
        # The switch for opening by itself, and why it may be waiting.
        self.auto = Gtk.Switch(valign=Gtk.Align.CENTER)
        self.auto.connect("notify::active", self._auto)
        self.auto_label = Gtk.Label(xalign=0, hexpand=True)
        auto = Gtk.Box(spacing=12)
        auto.add(self.auto_label)
        auto.add(self.auto)
        self.waiting = Gtk.Label(wrap=True, max_width_chars=44, xalign=0, no_show_all=True)
        for child in (row, self.status, auto, self.waiting, self.keyboard, self.copy):
            box.add(child)
        self.add(box)
        box.show_all()

    def refresh(self):
        app = self.app
        text = LABELS[app.conf["lang"]]
        self.set_title(text["title"])
        for mode, button in self.buttons.items():
            ctx = button.get_style_context()
            (ctx.add_class if mode == app.rotation.mode else ctx.remove_class)("mk-chosen-mode")
            self.labels[mode].set_text(text[mode])
        self.status.set_text(STATUS[app.conf["lang"]][app.rotation.status()])
        self.auto_label.set_text(text["auto_open"])
        self.auto.set_active(app.conf["auto_show"])
        name = app.conf["auto_show"] and app.conf["hide_on_keys"] and keyboards.attached()
        self.waiting.set_text(text["waiting"] % name if name else "")
        self.waiting.set_visible(bool(name))
        self.keyboard.set_label(text["hide" if app.visible else "show"])
        self.copy.set_label(text["details"])

    def center(self):
        g = self.app.screen_area()
        room = g.height - self.app.panel_px() - (self.app.board.h if self.app.visible else 0)
        w, h = self.get_size()
        self.move(g.x + max(0, (g.width - w) // 2), g.y + max(0, (room - h) // 2))

    def toggle(self):
        if self.get_visible():
            self.hide()
        else:
            self.refresh()
            self.center()
            self.show()
            self.present_with_time(Gdk.CURRENT_TIME)

    def _auto(self, switch, _param):
        if switch.get_active() != self.app.conf["auto_show"]:
            self.app.set_auto_open(switch.get_active())

    def _keyboard(self, _b):
        self.hide()
        if self.app.visible:
            self.app.minimize()
        else:
            self.app.open(manual=True)

    def _copy(self, _b):
        clip = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        found = ", ".join("%s (bus %02x%s)" % (name, bus, ", counts" if real else "") for name, bus, real in keyboards.read())
        clip.set_text(self.app.rotation.details() + "\nKeyboards: " + (found or "none"), -1)
        clip.store()
        self.copy.set_label(LABELS[self.app.conf["lang"]]["copied"])
        GLib.timeout_add_seconds(2, lambda: self.refresh() or False)


class App(Gtk.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.board = None

    # ---- life cycle -----------------------------------------------------
    def do_command_line(self, line):
        args = line.get_arguments()[1:]
        first = self.board is None
        if first:
            if "--quit" in args or "--hide" in args:
                return 0
            self._start()
        if "--quit" in args:
            self.stop()
        elif "--hide" in args:
            self.minimize()
        elif "--toggle" in args and self.visible:
            self.minimize()
        elif "--background" not in args:
            self.open(manual=True)
        return 0

    def _start(self):
        ignore_x_errors()
        self.conf = dict(DEFAULTS)
        try:
            with open(CONFIG, encoding="utf-8") as f:
                self.conf.update({k: v for k, v in json.load(f).items()
                                  if k in DEFAULTS and type(v) is type(DEFAULTS[k])})
        except (OSError, ValueError, AttributeError):
            pass
        self.conf["size"] = min(2, max(0, self.conf["size"]))
        if self.conf["lang"] not in LABELS:
            self.conf["lang"] = "en"
        self.keys = Keys()
        self.words = Words(LEARNED)
        self.typer = Typer(self.keys, self.words, self.conf["lang"])
        self._apply()
        self.visible = self.manual = False
        self.opened_for = None
        self.rotation = self.tray = None
        self.realign = 0
        self.last_input, self.hide_timer, self.layout_timer = "touch", 0, 0
        self.slide_timer, self.shown = 0, 0.0       # shown: 0 below the screen, 1 in place
        self.touch_began, self.touch_at = 0.0, None
        self.css = Gtk.CssProvider()
        screen = Gdk.Screen.get_default()
        Gtk.StyleContext.add_provider_for_screen(screen, self.css, Gtk.STYLE_PROVIDER_PRIORITY_USER + 1)
        self.rotation = Rotation(self._rotation_changed)
        self.board, self.bubble = Board(self), Bubble(self)
        self.board.rebuild()
        self.look = self._look()
        self.reserved = None
        self.bubble.place()
        self._show_bubble()
        self.picker = Picker(self)
        self.tray = self._make_tray()
        for name in ("size-changed", "monitors-changed"):
            screen.connect(name, self._later)
            screen.connect(name, self._align_soon)
        # The touchscreen comes back as a new device after sleep.
        Gdk.Display.get_default().get_default_seat().connect("device-added", self._align_soon)
        self._align_soon()
        self._rotation_changed()
        settings = Gtk.Settings.get_default()
        for name in ("gtk-theme-name", "gtk-font-name", "gtk-application-prefer-dark-theme"):
            settings.connect("notify::" + name, self._later)
        Gdk.Keymap.get_default().connect("keys-changed", lambda *_: self.keys.refresh())
        enable_accessibility()
        self.focus = FocusWatcher(self.on_focus)
        self.raw = RawInput(self.on_input)
        for s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
            GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, s, self.stop)
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGUSR1, self.removed)
        self.hold()

    def _make_tray(self):
        try:
            gi.require_version("XApp", "1.0")
            from gi.repository import XApp
            tray = XApp.StatusIcon()
            tray.set_name("mint-keyboard")
            tray.set_icon_name("mint-keyboard-symbolic")
        except (ImportError, ValueError):
            tray = Gtk.StatusIcon()
            tray.set_from_icon_name("mint-keyboard-symbolic")
            tray.connect("popup-menu", lambda *_: self.picker.toggle())
        tray.connect("activate", lambda *_: self.picker.toggle())
        return tray

    def _rotation_changed(self):
        if self.tray is None:
            return
        text = LABELS[self.conf["lang"]]
        self.tray.set_tooltip_text("%s: %s" % (text["title"], text[self.rotation.mode]))
        self.picker.refresh()
        if self.visible and self.board.page == "settings":
            self.board.show_page("settings")

    def _align_soon(self, *_):
        if not self.realign:
            self.realign = GLib.timeout_add(300, self._align_now)

    def _align_now(self):
        self.realign = 0
        self.rotation.align()
        # The panel may just have changed its height, or be starting again, which can take seconds.
        for wait in (500, 2000, 5000, 8000):
            GLib.timeout_add(wait, self._panel_settled)
        return False

    def _panel_settled(self):
        self.bubble.place()
        if self.visible:
            self._place()
        if self.picker.get_visible():
            self.picker.center()
        return False

    def removed(self):
        """The package is being removed (see packaging/prerm): leave the desktop as it was."""
        self.rotation.release()
        return self.stop()

    def stop(self):
        self.keys.close()
        self.quit()
        return False

    def save(self):
        os.makedirs(os.path.dirname(CONFIG), exist_ok=True)
        with open(CONFIG + ".tmp", "w", encoding="utf-8") as f:
            json.dump(self.conf, f, indent=1)
        os.replace(CONFIG + ".tmp", CONFIG)

    def _apply(self):
        t, c = self.typer, self.conf
        t.lang, t.autocorrect, t.suggest, t.autocap = c["lang"], c["autocorrect"], c["suggestions"], c["capitals"]

    # ---- screen and look -------------------------------------------------
    def screen_area(self):
        d = Gdk.Display.get_default()
        return (d.get_primary_monitor() or d.get_monitor(0)).get_geometry()

    def restyle(self, key_h):
        self.css.load_from_data(theme.stylesheet(key_h).encode())

    def _later(self, *_):
        """The screen turned or the theme changed: wait until it settles."""
        if self.layout_timer:
            GLib.source_remove(self.layout_timer)
        self.layout_timer = GLib.timeout_add(200, self._relayout)

    def _look(self):
        g, st = self.screen_area(), Gtk.Settings.get_default().props
        return (g.x, g.y, g.width, g.height, st.gtk_theme_name, st.gtk_font_name,
                st.gtk_application_prefer_dark_theme, self.conf["size"])

    def _relayout(self):
        self.layout_timer = 0
        if self._look() == self.look:       # only the room for windows changed, often by our own doing
            if self.visible:
                self._place()               # the panel may have changed
            return False
        self.look = self._look()
        self.board.rebuild()
        self.bubble.place()
        if self.visible:
            self._place()
        return False

    # ---- showing and hiding ----------------------------------------------
    def panel_px(self):
        """Height of the desktop's panel at the bottom of the screen."""
        g, s = self.screen_area(), self.board.get_scale_factor()
        root_h = Gdk.Screen.get_default().get_height() * s
        own = {w.get_window().get_xid() for w in (self.board, self.bubble) if w.get_window()}
        return self.keys.panel_height(own, g.x * s, (g.x + g.width) * s, (g.y + g.height) * s, root_h) // s

    def _place(self):
        """Bottom of the screen, just above the desktop's panel, which stays usable."""
        g, s = self.screen_area(), self.board.get_scale_factor()
        root_h = Gdk.Screen.get_default().get_height() * s
        x0, x1 = g.x * s, (g.x + g.width) * s
        self.board_y = g.y + g.height - self.panel_px() - self.board.h
        self._move_board()
        room = (self.board.get_window().get_xid(), root_h - self.board_y * s, x0, x1)
        if room != self.reserved:
            self.reserved = room
            self.keys.reserve_bottom(*room)

    def _move_board(self):
        g = self.screen_area()
        self.board.move(g.x, self.board_y + round((1 - self.shown) * (g.y + g.height - self.board_y)))

    def _can_slide(self):
        """Not when the desktop's animations are off, or when it would cross a screen placed below."""
        g, d = self.screen_area(), Gdk.Display.get_default()
        others = [d.get_monitor(i).get_geometry() for i in range(d.get_n_monitors())]
        return Gtk.Settings.get_default().props.gtk_enable_animations and not any(
            o.y >= g.y + g.height and o.x < g.x + g.width and o.x + o.width > g.x for o in others)

    def _slide(self, end):
        """Rise into place (end 1) or drop below the screen (end 0), from wherever it is now."""
        if self.slide_timer:
            GLib.source_remove(self.slide_timer)
            self.slide_timer = 0
        start, asked, began = self.shown, time.monotonic(), None
        length = (SLIDE_IN if end else SLIDE_OUT) * abs(end - start)

        def step():
            nonlocal began
            now = time.monotonic()
            if began is None:
                if end and not self.board.painted and now - asked < .25:
                    return True                 # rise only once there is something to see
                began = now
            t = min(1, (now - began) / length) if length else 1
            self.shown = start + (end - start) * (1 - (1 - t) ** 3 if end else t * t)
            if t < 1:
                self._move_board()
                return True
            self.slide_timer = 0
            self._slid(end)
            return False

        if self._can_slide():
            self.slide_timer = GLib.timeout_add(8, step)
        else:
            self._slid(end)

    def _slid(self, end):
        self.shown = float(end)
        if end:
            self._move_board()
        else:
            self.board.hide()
            self._show_bubble()

    def open(self, manual=False):
        self._cancel_hide()
        self.opened_for = self.focus.current
        self.manual = manual or (self.manual and self.visible)
        if self.visible:
            return
        self.visible = True
        self.bubble.hide()
        self.board.set_type_hint(Gdk.WindowTypeHint.NOTIFICATION if self.keys.fullscreen_active()
                                 else Gdk.WindowTypeHint.DOCK)     # stay above full-screen programs too
        self.board.shift, self.board.mods = 0, set()
        self.board.show_page("abc")
        self.board.realize()
        if not self.board.get_mapped():
            self.board.painted, self.shown = False, 0.0 if self._can_slide() else 1.0
        self._place()
        self.board.show_all()
        self._place()
        self.board.get_window().raise_()
        self._slide(1)

    def minimize(self):
        self._cancel_hide()
        if self.visible:
            self.visible = self.manual = False
            self.board.cancel_all()
            if self.reserved:                   # windows take their room back at once
                self.keys.reserve_bottom(self.reserved[0], 0, 0, 0)
                self.reserved = None
            self._slide(0)
        elif not self.slide_timer:
            self._show_bubble()

    def _show_bubble(self):
        if self.conf["button"] and not self.visible:
            self.bubble.show()
            self.bubble.place()

    def _cancel_hide(self):
        if self.hide_timer:
            GLib.source_remove(self.hide_timer)
            self.hide_timer = 0

    def _hide_now(self):
        self.hide_timer = 0
        self.minimize()
        return False

    def set_auto_open(self, on):
        self.conf["auto_show"] = on
        self.save()
        self.picker.refresh()
        if self.visible and self.board.page == "settings":
            self.board.show_page("settings")

    def may_open(self):
        """May the keyboard open by itself now?"""
        return self.conf["auto_show"] and not (self.conf["hide_on_keys"] and keyboards.attached())

    def on_focus(self, kind, acc):
        self.typer.reset()
        self.typer.kind = kind or "text"
        # A menu selects its search box by itself: there, wait until the box is tapped.
        if kind and not (in_menu(acc) and not self._box_under_finger()
                         and not (self.visible and acc == self.opened_for)):
            self._cancel_hide()
            if self.may_open() and self.last_input != "key":
                self.open()
        elif self.visible and not self.manual and not self.hide_timer:
            self.hide_timer = GLib.timeout_add(350, self._hide_now)
        if self.visible:
            self.board.refresh_labels()

    def on_input(self, kind, code=0):
        if kind == "key":
            if not self.keys.is_typing_key(code):
                return
            self.last_input = kind
            self.typer.reset()
            if self.visible and self.conf["hide_on_keys"]:
                self.minimize()
            return
        if kind == "touch-end":
            self.touch_ended()
            return
        now = time.monotonic()
        if kind == "touch":
            self.touch_began, self.touch_at = now, None
            GLib.timeout_add(25, self._touch_landed, now)
        x, y = self.keys.pointer()
        s = self.board.get_scale_factor()
        g = self.screen_area()
        if self.visible and self.board_y * s <= y < (self.board_y + self.board.h) * s and g.x * s <= x < (g.x + g.width) * s:
            return
        self.last_input = kind
        self.typer.reset()
        if self.visible:
            self.board.refresh_chips()
        elif kind == "button" and now - self.touch_began > 1 and self.may_open():
            GLib.timeout_add(180, self._tapped_same_box)

    def _touch_landed(self, began):
        """Where the finger came down; the pointer follows it a moment later."""
        if began == self.touch_began:
            self.touch_at = self.keys.pointer()
        return False

    def touch_ended(self):
        """Only a tap brings the keyboard back: a finger that moved or stayed was scrolling or selecting."""
        if self.visible or time.monotonic() - self.touch_began > TAP_TIME:
            return
        if self.touch_at:
            (x0, y0), (x, y) = self.touch_at, self.keys.pointer()
            if abs(x - x0) + abs(y - y0) > TAP_MOVE * self.board.get_scale_factor():
                return
        if self.may_open():
            GLib.timeout_add(180, self._tapped_same_box)

    def _tapped_same_box(self):
        """Tapping the text box that is already selected brings the keyboard back."""
        if not self.visible and self._box_under_finger():
            self.open()
        return False

    def _box_under_finger(self):
        x, y = self.keys.pointer()
        s = self.board.get_scale_factor()
        # On a scaled (HiDPI) desktop some programs report pixels and others scaled units.
        return self.focus.current_has(x, y) or s > 1 and self.focus.current_has(x // s, y // s)

    # ---- keys -------------------------------------------------------------
    def type_char(self, c):
        b = self.board
        if b.mods:
            self.keys.text(c.lower(), tuple(b.mods))
            b.mods = set()
            self.typer.reset()
        else:
            self.typer.char(c)
        if b.shift == 1:
            b.shift = 0
        self._after()

    def _after(self):
        if self.board.shift == 0 and self.typer.wants_capital:
            self.board.shift = 1
        self.board.refresh_labels()

    def act(self, name):
        b, t = self.board, self.typer
        if len(name) == 1:
            self.type_char(name.upper() if b.shift else name)
        elif name == "@space":
            t.char(" ")
            if b.page in ("sym", "sym2"):
                b.show_page("abc")
            self._after()
        elif name == "@enter":
            if t.smart:
                t.char("\n")
            else:
                self.keys.press("enter")
            self._after()
        elif name == "@backspace":
            t.backspace()
            b.refresh_labels()
        elif name == "@shift":
            now = time.monotonic()
            b.shift = 2 if b.shift == 1 and now - b.last_shift < .4 else 0 if b.shift else 1
            b.last_shift = now
            b.refresh_labels()
        elif name == "@lang":
            self.conf["lang"] = "es" if self.conf["lang"] == "en" else "en"
            self._apply()
            self.save()
            b.built = {}
            b.show_page(b.page)
            self._rotation_changed()
        elif name in ("@sym", "@sym2", "@abc"):
            b.show_page(name[1:])
        elif name in ("@edit", "@settings"):
            b.show_page("abc" if b.page == name[1:] else name[1:])
        elif name == "@minimize":
            self.minimize()
        elif name in ("@ctrl", "@alt"):
            b.mods ^= {name[1:]}
            b.show_page("abc" if b.mods else "edit")
        elif name in SHORTCUTS:
            self.keys.text(SHORTCUTS[name], ("ctrl",))
            t.reset()
            b.refresh_labels()
        elif name.startswith("pick:"):
            t.pick(name[5:])
            self._after()
        elif name == "undo":
            t.undo_fix()
            b.refresh_labels()
        elif name.startswith("@set:"):
            self.conf[name[5:]] = not self.conf[name[5:]]
            self._apply()
            self.save()
            self.picker.refresh()
            b.show_page("settings")
        elif name.startswith("@rot:"):
            self.rotation.choose(name[5:])
        elif name == "@size":
            self.conf["size"] = (self.conf["size"] + 1) % 3
            self.save()
            GLib.idle_add(self._relayout)
        elif name == "@forget":
            self.words.learned.clear()
            self.words.save()
            b.show_page("settings")
        elif name == "@quit":
            GLib.idle_add(self.stop)
        else:                                   # esc, tab, arrows, home, end...
            self.keys.press(name[1:], mods=tuple(b.mods))
            t.reset()
            b.refresh_labels()


def main():
    if os.environ.get("XDG_SESSION_TYPE") == "wayland" and not os.environ.get("MINT_KEYBOARD_FORCE"):
        print("mint-keyboard needs an X11 session (the normal Linux Mint Xfce session).", file=sys.stderr)
        return 1
    return App().run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
