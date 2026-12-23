"""Takes colours from the desktop's current GTK theme."""
from gi.repository import Gtk

# Mint-Y-Dark-Blue, used when a theme does not name its colours.
DEFAULT = {"bg": (46, 46, 51), "fg": (218, 218, 218), "accent": (12, 117, 222), "on_accent": (255, 255, 255)}
NAMES = {"bg": "theme_bg_color", "fg": "theme_fg_color", "accent": "theme_selected_bg_color",
         "on_accent": "theme_selected_fg_color"}


def mix(a, b, t):
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def css(c, alpha=1):
    return "rgba(%d,%d,%d,%s)" % (*c, alpha)


def light(c):
    return (c[0] * 299 + c[1] * 587 + c[2] * 114) / 1000 > 128


def palette():
    probe = Gtk.Window()
    ctx = probe.get_style_context()
    out = dict(DEFAULT)
    for key, name in NAMES.items():
        ok, c = ctx.lookup_color(name)
        if ok:
            out[key] = tuple(round(v * 255) for v in (c.red, c.green, c.blue))
    probe.destroy()
    if light(out["bg"]) == light(out["fg"]):
        out["bg"], out["fg"] = DEFAULT["bg"], DEFAULT["fg"]
    return out


def stylesheet(key_h):
    p = palette()
    bg, fg, accent = p["bg"], p["fg"], p["accent"]
    if light(bg):
        board, key, special, pressed = mix(bg, (0, 0, 0), .06), (255, 255, 255), mix(bg, fg, .16), mix(bg, fg, .3)
    else:
        board, key, special, pressed = mix(bg, (0, 0, 0), .28), mix(bg, fg, .13), mix(bg, fg, .02), mix(bg, fg, .36)
    dim = mix(board, fg, .6)
    size = max(14, round(key_h * .30))
    radius = max(6, round(key_h * .13))
    return f"""
    window.mk-board {{ background: {css(board)}; }}
    window.mk-float {{ background: transparent; }}
    .mk-key {{ background: {css(key)}; color: {css(fg)}; border-radius: {radius}px; font-size: {size}px;
      padding: 0; margin: 0; }}
    .mk-special {{ background: {css(special)}; font-size: {round(size * .72)}px; }}
    .mk-space {{ color: {css(dim)}; font-size: {round(size * .62)}px; }}
    .mk-small {{ font-size: {round(size * .62)}px; }}
    .mk-accent, .mk-on {{ background: {css(accent)}; color: {css(p["on_accent"])}; }}
    .mk-hint {{ color: {css(dim)}; font-size: {round(size * .48)}px; background: transparent; }}
    .mk-chip {{ background: transparent; color: {css(fg)}; border-radius: {radius}px; font-size: {round(size * .74)}px; }}
    .mk-best {{ color: {css(mix(accent, fg, .45 if not light(bg) else 0))}; font-weight: bold; }}
    .mk-tool {{ background: transparent; color: {css(dim)}; border-radius: {radius}px; }}
    .mk-pop {{ background: {css(mix(key, fg, .12))}; color: {css(fg)}; border-radius: {radius}px; font-size: {size}px; }}
    .mk-pressed {{ background: {css(pressed)}; }}
    .mk-chosen {{ background: {css(accent)}; color: {css(p["on_accent"])}; }}
    .mk-choice {{ padding: 16px 14px; border-radius: 10px; }}
    .mk-chosen-mode, .mk-chosen-mode:hover {{ background: {css(accent)}; border-color: {css(accent)}; }}
    .mk-chosen-mode label, .mk-chosen-mode image {{ color: {css(p["on_accent"])}; }}
    .mk-bubble {{ background: {css(accent)}; color: {css(p["on_accent"])}; border-radius: 999px; }}
    """
