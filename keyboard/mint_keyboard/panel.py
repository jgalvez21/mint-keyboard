"""Keeps the Xfce panel right when the screen turns.

fit(output) is called about 0.3 s after every change of the screen, with
output["name"] and output["area"] = (width, height, x, y).
"""
import json
import os

from gi.repository import GLib

from .system import log, run

# Version 1.1 of the separate rotation tool made the panel smaller in vertical
# mode and kept the panel's own sizes here.  They are put back once.
OLD_BACKUP = os.path.join(GLib.get_user_config_dir(), "mint-rotate", "panel.json")


def set_property(prop, value, kind="uint"):
    command = ["xfconf-query", "-c", "xfce4-panel", "-p", prop]
    command += ["-r"] if value is None else ["-n", "-t", kind, "-s", str(value)]
    return run(*command) is not None


class Panel:
    def fit(self, output):
        self.restore_old_sizes()

    def restore_old_sizes(self):
        try:
            with open(OLD_BACKUP) as file:
                saved = json.load(file)
        except FileNotFoundError:
            return
        except (OSError, ValueError) as error:
            log(error)
            return
        if all([set_property(prop, old) for prop, old in saved.items()]):
            os.remove(OLD_BACKUP)
