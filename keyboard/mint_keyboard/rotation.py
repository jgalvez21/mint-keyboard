"""Screen rotation for touch PCs on Xfce (X11).

Turns the built-in screen with the motion sensor, keeps touch lined up with
the picture, and lets the user lock the screen horizontal or vertical.
"""
import glob
import json
import os
import re

from gi.repository import Gio, GLib

from .panel import Panel
from .system import log, run, write_json

# The folder of the separate rotation tool this grew from, so its setting is kept.
CONFIG = os.path.join(GLib.get_user_config_dir(), "mint-rotate", "settings.json")

SENSOR_NAME = "net.hadess.SensorProxy"
SENSOR_PATH = "/net/hadess/SensorProxy"
# What the sensor service reports -> what xrandr calls it.
SENSOR_TO_ROTATION = {
    "normal": "normal", "bottom-up": "inverted",
    "left-up": "left", "right-up": "right",
}
# The two ways round for each lock; the first is used when nothing else decides.
SIDES = {"horizontal": ("normal", "inverted"), "vertical": ("right", "left")}
MODES = ("auto", "horizontal", "vertical")
# How long the PC must stay in a new position before the screen turns.
SETTLE_MS = 400

ROTATION_MATRIX = {
    "normal": ((1, 0, 0), (0, 1, 0)),
    "left": ((0, -1, 1), (1, 0, 0)),
    "right": ((0, 1, 0), (-1, 0, 1)),
    "inverted": ((-1, 0, 1), (0, -1, 1)),
}


def parse_xrandr(text):
    """Return (desktop size, connected outputs) from `xrandr --query`."""
    size = re.search(r"current (\d+) x (\d+)", text)
    desktop = (int(size[1]), int(size[2])) if size else None
    outputs = []
    pattern = re.compile(
        r"^(\S+) connected( primary)?"
        r"(?: (\d+)x(\d+)\+(\d+)\+(\d+))?(?: (left|right|inverted))? ?\(", re.M)
    for m in pattern.finditer(text):
        outputs.append({
            "name": m[1], "primary": bool(m[2]),
            "area": tuple(int(m[i]) for i in (3, 4, 5, 6)) if m[3] else None,
            "rotation": m[7] or "normal",
        })
    return desktop, outputs


def pick_builtin(outputs):
    """The built-in panel, or the only sensible stand-in for it."""
    active = [o for o in outputs if o["area"]]
    for output in active:
        if re.match(r"(eDP|LVDS|DSI)", output["name"], re.I):
            return output
    return next((o for o in active if o["primary"]), active[0] if len(active) == 1 else None)


def touch_matrix(rotation, area, desktop):
    """Nine numbers mapping a touch on the panel to its place on the desktop."""
    width, height, x, y = area
    (a, b, c), (d, e, f) = ROTATION_MATRIX[rotation]
    sx, sy = width / desktop[0], height / desktop[1]
    return [a * sx, b * sx, c * sx + x / desktop[0],
            d * sy, e * sy, f * sy + y / desktop[1],
            0, 0, 1]


def is_direct(event_node, sysfs="/sys"):
    """True for devices touched on the screen itself (touchscreen, screen pen)."""
    path = f"{sysfs}/class/input/{os.path.basename(event_node)}/device/properties"
    try:
        with open(path) as file:
            # The kernel prints long bitmaps as several words, lowest bits last.
            return bool(int(file.read().split()[-1], 16) & 0b10)
    except (OSError, ValueError, IndexError):
        return False


def choose_locked_rotation(mode, previous_mode, current, held):
    """Which way round to lock. Choosing the active lock again flips it."""
    first, second = SIDES[mode]
    if mode == previous_mode and current in SIDES[mode]:
        return second if current == first else first
    for candidate in (held, current):
        if candidate in SIDES[mode]:
            return candidate
    return first


class Screen:
    """The built-in screen, and the touch devices and panel that belong to it."""

    def __init__(self):
        self.panel = Panel()

    def read(self):
        desktop, outputs = parse_xrandr(run("xrandr", "--query") or "")
        return desktop, pick_builtin(outputs)

    def rotate(self, rotation):
        _, output = self.read()
        if not output:
            return False
        if output["rotation"] != rotation and run(
                "xrandr", "--output", output["name"], "--rotate", rotation) is None:
            return False
        self.align_touch()
        return True

    def touch_devices(self):
        devices = []
        for device in (run("xinput", "list", "--id-only") or "").split():
            device = device.lstrip("∼~")
            if not device.isdigit():
                continue
            props = run("xinput", "list-props", device) or ""
            node = re.search(r'Device Node \(\d+\):\s*"([^"]+)"', props)
            if node and "Coordinate Transformation Matrix" in props and is_direct(node[1]):
                name = re.search(r"Device '(.*)':", props)
                devices.append((device, name[1] if name else device))
        return devices

    def align_touch(self):
        """Line touch up with the screen as it is now."""
        desktop, output = self.read()
        if not (desktop and output):
            return
        matrix = [f"{n:.6f}" for n in
                  touch_matrix(output["rotation"], output["area"], desktop)]
        for device, _ in self.touch_devices():
            run("xinput", "set-prop", device, "Coordinate Transformation Matrix", *matrix)

    def fit_panel(self):
        _, output = self.read()
        if output:
            self.panel.fit(output)


class Sensor:
    """Follows the motion sensor through iio-sensor-proxy."""

    def __init__(self, on_change):
        self.on_change = on_change
        self.proxy = None
        self.error = None
        self.claimed = False
        self.claiming = False
        Gio.bus_watch_name(Gio.BusType.SYSTEM, SENSOR_NAME, Gio.BusNameWatcherFlags.NONE,
                           self._appeared, self._vanished)
        bus = Gio.bus_get_sync(Gio.BusType.SYSTEM)
        bus.signal_subscribe("org.freedesktop.login1", "org.freedesktop.login1.Manager",
                             "PrepareForSleep", "/org/freedesktop/login1", None,
                             Gio.DBusSignalFlags.NONE, self._sleep_changed)

    def _property(self, name):
        value = self.proxy.get_cached_property(name) if self.proxy else None
        return value.unpack() if value is not None else None

    @property
    def available(self):
        return bool(self._property("HasAccelerometer"))

    @property
    def rotation(self):
        """The way the PC is held, or None when unknown."""
        if not (self.available and self.claimed):
            return None
        return SENSOR_TO_ROTATION.get(self._property("AccelerometerOrientation"))

    def _appeared(self, bus, _name, _owner):
        try:
            self.proxy = Gio.DBusProxy.new_sync(
                bus, Gio.DBusProxyFlags.NONE, None, SENSOR_NAME, SENSOR_PATH, SENSOR_NAME)
        except GLib.Error as error:
            self.error = error.message
            log(error.message)
            return
        self.proxy.connect("g-properties-changed", self._changed)
        self._claim()
        self.on_change()

    def _vanished(self, _bus, _name):
        self.proxy = None
        self.claimed = self.claiming = False
        self.on_change()

    def _changed(self, *_args):
        self._claim()
        self.on_change()

    def _claim(self):
        if not self.available:
            self.claimed = False
        elif not (self.claimed or self.claiming):
            self.claiming = True
            self.proxy.call("ClaimAccelerometer", None, Gio.DBusCallFlags.NONE, -1, None,
                            self._claim_done)

    def _claim_done(self, proxy, result):
        if proxy is not self.proxy:
            return
        self.claiming = False
        try:
            proxy.call_finish(result)
            self.claimed, self.error = True, None
        except GLib.Error as error:
            self.error = error.message
            log(error.message)
        self.on_change()

    def _sleep_changed(self, _bus, _sender, _path, _iface, _signal, parameters):
        going_to_sleep, = parameters.unpack()
        if going_to_sleep or not self.proxy:
            return
        # Some sensors stay silent after sleep until they are asked for again.
        if self.claimed:
            self.proxy.call("ReleaseAccelerometer", None, Gio.DBusCallFlags.NONE, -1, None, None)
        self.claimed = False
        self._claim()


class Settings:
    def __init__(self):
        self.mode, self.rotation = "auto", "normal"
        try:
            with open(CONFIG) as file:
                saved = json.load(file)
            if saved["mode"] in MODES and saved["rotation"] in ROTATION_MATRIX:
                self.mode, self.rotation = saved["mode"], saved["rotation"]
        except (OSError, ValueError, KeyError, TypeError):
            pass

    def save(self):
        try:
            write_json(CONFIG, {"mode": self.mode, "rotation": self.rotation})
        except OSError as error:
            log(error)


class Rotation:
    """Decides which way the screen goes.  on_change() is called when the state changes."""

    def __init__(self, on_change):
        self.on_change = on_change
        self.settle = 0
        self.turned = True
        self.settings = Settings()
        self.screen = Screen()
        self.sensor = None
        self.sensor = Sensor(self._sensor_changed)
        if self.settings.mode != "auto":
            self.turned = self.screen.rotate(self.settings.rotation)

    @property
    def mode(self):
        return self.settings.mode

    def choose(self, mode):
        _, output = self.screen.read()
        current = output["rotation"] if output else "normal"
        if mode == "auto":
            target = self.sensor.rotation or current
        else:
            target = choose_locked_rotation(
                mode, self.settings.mode, current, self.sensor.rotation)
        self._cancel_settle()
        self.settings.mode = mode
        self.turned = self.screen.rotate(target)
        if self.turned:
            self.settings.rotation = target
        self.settings.save()
        self.on_change()

    def _cancel_settle(self):
        if self.settle:
            GLib.source_remove(self.settle)
            self.settle = 0

    def _sensor_changed(self):
        if self.sensor is None:
            return
        self._cancel_settle()
        if self.settings.mode == "auto" and self.sensor.rotation:
            self.settle = GLib.timeout_add(SETTLE_MS, self._follow_sensor)
        self.on_change()

    def _follow_sensor(self):
        self.settle = 0
        if self.settings.mode == "auto" and self.sensor.rotation:
            self.turned = self.screen.rotate(self.sensor.rotation)
            self.on_change()
        return False

    def align(self):
        """The screen or its devices changed: touch and the panel must follow."""
        self.screen.align_touch()
        self.screen.fit_panel()

    def release(self):
        """Nothing will turn the screen after this: leave it horizontal, with the panel's own sizes."""
        _, output = self.screen.read()
        if output and output["area"][1] > output["area"][0]:
            self.screen.rotate("normal")
        self.screen.panel.restore()

    def status(self):
        """Which sentence describes the state; see STATUS in layouts."""
        if not self.turned:
            return "failed"
        if self.mode != "auto":
            return "locked"
        if self.sensor.rotation:
            return "following"
        return "waiting" if self.sensor.available else "no_sensor"

    def details(self):
        """What is needed to work out a problem from afar. Nothing personal."""
        def read(path):
            try:
                with open(path) as file:
                    return file.read().strip()
            except OSError:
                return "?"
        desktop, output = self.screen.read()
        sensors = [f"{os.path.basename(os.path.dirname(p))}={read(p)}"
                   for p in sorted(glob.glob("/sys/bus/iio/devices/*/name"))]
        modules = sorted(m for m in os.listdir("/sys/module")
                         if re.search(r"ish|hid_sensor|hp_wmi|intel_vbtn|intel_hid", m))
        others = [os.path.basename(p) for p in
                  glob.glob(os.path.join(GLib.get_user_config_dir(), "autostart", "*otat*"))]
        return "\n".join((
            "Mint Keyboard rotation details",
            f"PC: {read('/sys/class/dmi/id/product_name')}",
            f"System: {GLib.get_os_info('PRETTY_NAME')}, kernel {os.uname().release}, "
            f"{os.environ.get('XDG_SESSION_TYPE', '?')}",
            f"Mode: {self.settings.mode}, saved {self.settings.rotation}",
            f"Sensor service: {'running' if self.sensor.proxy else 'not running'}, "
            f"accelerometer {self.sensor.available}, claimed {self.sensor.claimed}, "
            f"reports {self.sensor._property('AccelerometerOrientation')}, "
            f"error {self.sensor.error}",
            f"Kernel sensors: {', '.join(sensors) or 'none'}",
            f"Modules: {', '.join(modules) or 'none'}",
            f"Screen: {output} on {desktop}",
            f"Touch: {', '.join(n for _, n in self.screen.touch_devices()) or 'none found'}",
            f"Other rotation autostarts: {', '.join(others) or 'none'}",
        ))
