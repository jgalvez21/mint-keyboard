"""Keeps the Xfce panel right when the screen turns.

fit(output) is called about 0.3 s after every change of the screen, with
output["name"] and output["area"] = (width, height, x, y).

A panel that fills a horizontal screen is too long for a vertical one, and Xfce
then cuts off its right end.  In vertical mode the panel is made a little
smaller, together with the parts that do not follow its size by themselves: the
clock's font, the workspace switcher, the tray and the icons of open windows.
The panel's own settings stay on disk meanwhile, so they come back even after a
crash or a logout in vertical mode.
"""
import json
import os
import re
import subprocess

from gi.repository import GLib

from .system import log, run, write_json

CONFIG = GLib.get_user_config_dir()
BACKUP = os.path.join(CONFIG, "mint-keyboard", "panel.json")
DOCKLIKE = os.path.join(CONFIG, "xfce4", "panel", "docklike-{}.rc")

# Version 1.1 of the separate rotation tool made the panel smaller in vertical
# mode and kept the panel's own sizes here.  They are put back once.
OLD_BACKUP = os.path.join(CONFIG, "mint-rotate", "panel.json")

# Size in vertical mode.  Less than this cuts into the icons of open windows.
SCALE = 0.86
PART_SCALE = 0.77       # for the clock's font and the tray's icons, which can go lower
DEFAULT_SIZE = 48       # what Xfce uses when no size was ever chosen
SMALLEST_SIZE = 16


def set_property(prop, value, kind="uint"):
    command = ["xfconf-query", "-c", "xfce4-panel", "-p", prop]
    command += ["-r"] if value is None else ["-n", "-t", kind, "-s", str(value)]
    return run(*command) is not None


def parse(listing):
    """{property: value} from `xfconf-query -c xfce4-panel -lv`."""
    found = {}
    for line in listing.splitlines():
        parts = line.split(None, 1)
        if parts and parts[0].startswith("/"):
            found[parts[0]] = parts[1].strip() if len(parts) > 1 else ""
    return found


def automatic_icon_size(size):
    """The icon size Xfce 4.20 picks for a panel of this size."""
    for icon, room in ((12, 20), (16, 28), (24, 36), (32, 42)):
        if size < room:
            return icon
    return size - 4


def docklike_icon_size(size):
    """The icon size the Docklike plugin picks when none is forced."""
    for icon, most in ((size - 6, 20), (16, 28), (24, 38), (32, 41)):
        if size <= most:
            return icon
    return int(size * 0.8)


def smaller_font(font):
    """'Sans Bold 14' -> 'Sans Bold 11'; None if the font names no size."""
    match = re.fullmatch(r"(.*\s)(\d+(?:\.\d+)?)", font)
    return f"{match[1]}{max(6, round(float(match[2]) * PART_SCALE))}" if match else None


def bars(props, output_name):
    """The panels along the width of this screen: [(path, size, plugin ids)]."""
    found = []
    for path in sorted({m[0] for m in (re.match(r"/panels/panel-\d+(?=/)", p) for p in props) if m}):
        # A property without plugins is what a deleted panel leaves behind.
        plugins = re.findall(r"\d+", props.get(f"{path}/plugin-ids", ""))
        if not plugins or props.get(f"{path}/mode", "0") != "0":
            continue
        output = props.get(f"{path}/output-name") or "Automatic"
        if output not in ("Automatic", "Primary") and output_name not in output:
            continue
        found.append((path, int(props.get(f"{path}/size", DEFAULT_SIZE)), plugins))
    return found


def vertical_changes(props, output_name):
    """{property: (type, value now or None if unset, value in vertical mode)}."""
    changes = {}

    def change(prop, kind, new):
        old = props.get(prop)
        if new is not None and str(new) != old:
            changes[prop] = (kind, old, new)

    for path, size, plugins in bars(props, output_name):
        icon = int(props.get(f"{path}/icon-size", 0)) or automatic_icon_size(size)
        change(f"{path}/size", "uint", max(SMALLEST_SIZE, round(size * SCALE)))
        change(f"{path}/icon-size", "uint", max(1, int(icon * SCALE)))
        for plugin in (f"/plugins/plugin-{number}" for number in plugins):
            kind = props.get(plugin)
            if kind == "clock":
                for font in ("digital-time-font", "digital-date-font"):
                    change(f"{plugin}/{font}", "string",
                           smaller_font(props.get(f"{plugin}/{font}", "")))
            elif kind == "pager" and props.get(f"{plugin}/rows", "1") == "1":
                # Two workspaces above each other take half the width.
                change(f"{plugin}/rows", "uint", 2)
            elif kind == "systray":
                # Square icons get a full panel height of width each.
                if props.get(f"{plugin}/square-icons") == "true":
                    change(f"{plugin}/square-icons", "bool", "false")
                icon = int(props.get(f"{plugin}/icon-size", 0))     # 0 follows the panel
                if icon > 16:
                    change(f"{plugin}/icon-size", "int", max(16, int(icon * PART_SCALE)))
    return changes


class Panel:
    def fit(self, output):
        self.restore_old_sizes()
        width, height = output["area"][:2]
        if height > width:
            self.make_vertical(output["name"])
        else:
            self.restore()

    def make_vertical(self, output_name):
        if os.path.exists(BACKUP):
            return
        props = parse(run("xfconf-query", "-c", "xfce4-panel", "-lv") or "")
        changes = vertical_changes(props, output_name)
        if not changes:
            return
        self.free_docklike_icons(props, output_name)
        try:
            write_json(BACKUP, {prop: (kind, old) for prop, (kind, old, _) in changes.items()})
        except OSError as error:
            log(error)      # without a backup the panel is left alone
            return
        for prop, (kind, _, new) in changes.items():
            set_property(prop, new, kind)

    def restore(self):
        saved = self.read(BACKUP)
        if saved and all([set_property(prop, old, kind) for prop, (kind, old) in saved.items()]):
            os.remove(BACKUP)

    def free_docklike_icons(self, props, output_name):
        """Let the icons of open windows follow the panel's size.

        Docklike can force one icon size, which a smaller panel then cuts off.
        It reads that setting only when it starts, so it is turned off once and
        for good, and only where Docklike picks the same size by itself in
        horizontal mode: there nothing changes.
        """
        changed = False
        for _, size, plugins in bars(props, output_name):
            for number in plugins:
                if props.get(f"/plugins/plugin-{number}") != "docklike":
                    continue
                path = DOCKLIKE.format(number)
                try:
                    with open(path) as file:
                        text = file.read()
                    if (re.search(r"^forceIconSize=true$", text, re.M)
                            and re.search(rf"^iconSize={docklike_icon_size(size)}$", text, re.M)):
                        with open(path, "w") as file:
                            file.write(text.replace("forceIconSize=true", "forceIconSize=false"))
                        changed = True
                except OSError as error:
                    log(error)
        if changed:
            run("xfce4-panel", "--restart")
            GLib.timeout_add_seconds(4, self.start_if_gone)

    @staticmethod
    def start_if_gone():
        """A restarting panel now and then finds its old self still there, and gives up."""
        if run("pgrep", "-x", "xfce4-panel") is None:
            try:
                subprocess.Popen(["xfce4-panel"], start_new_session=True,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except OSError as error:
                log(error)
        return False

    def restore_old_sizes(self):
        saved = self.read(OLD_BACKUP)
        if saved and all([set_property(prop, old) for prop, old in saved.items()]):
            os.remove(OLD_BACKUP)

    @staticmethod
    def read(path):
        try:
            with open(path) as file:
                return json.load(file)
        except FileNotFoundError:
            return None
        except (OSError, ValueError) as error:
            log(error)
            return None
