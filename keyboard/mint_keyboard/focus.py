"""Finds out, through the accessibility service, when a text box is selected."""
import gi

gi.require_version("Atspi", "2.0")
from gi.repository import Atspi, Gio, GLib  # noqa: E402

R, S = Atspi.Role, Atspi.StateType
# ArtCraft's WordCraft reports its page as a plain canvas with this name.
DOCUMENTS = {"Document", "Documento"}

# libatspi prints one line per item for some programs, which would fill the session log.
GLib.log_set_handler("atspi", GLib.LogLevelFlags.LEVEL_WARNING | GLib.LogLevelFlags.LEVEL_MESSAGE,
                     lambda *_: None, None)


def enable_accessibility():
    """Programs report their text boxes only while this is on."""
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        bus.call_sync("org.a11y.Bus", "/org/a11y/bus", "org.freedesktop.DBus.Properties", "Set",
                      GLib.Variant("(ssv)", ("org.a11y.Status", "IsEnabled", GLib.Variant("b", True))),
                      None, Gio.DBusCallFlags.NONE, 3000, None)
        return True
    except GLib.Error as e:
        print("mint-keyboard: accessibility service:", e.message)
        return False


def in_menu(acc):
    """Is this the search box of the start menu, which selects itself whenever the menu opens?"""
    try:
        with open("/proc/%d/cmdline" % acc.get_process_id(), "rb") as f:
            command = f.read()
    except (GLib.Error, OSError):
        return False
    # The panel runs its menus itself or in a helper stored in .../xfce4/panel/.
    return any(name in command for name in (b"xfce4-panel", b"/xfce4/panel/", b"xfce4-appfinder"))


def classify(acc):
    """"text", "password", "terminal", or None when it is not a text box."""
    try:
        role = acc.get_role()
        if role == R.PASSWORD_TEXT:
            return "password"
        if role == R.TERMINAL:
            return "terminal"
        st = acc.get_state_set()
        if st.contains(S.EDITABLE) and not st.contains(S.READ_ONLY):
            return "text"
        if role == R.CANVAS and (acc.get_name() or "") in DOCUMENTS:
            return "text"
        if role == R.ENTRY and st.contains(S.ENABLED) and not st.contains(S.READ_ONLY):
            return "text"
    except GLib.Error:
        pass
    return None


class FocusWatcher:
    """callback(kind, accessible); kind None means focus left the text box."""

    def __init__(self, callback):
        self.callback = callback
        self.current = None
        Atspi.init()
        Atspi.set_timeout(300, 1500)
        self.listener = Atspi.EventListener.new(self._event)
        for name in ("object:state-changed:focused", "window:deactivate", "object:state-changed:defunct"):
            self.listener.register(name)

    def _event(self, e):
        try:
            if e.type.startswith("object:state-changed:focused"):
                if e.detail1:
                    kind = classify(e.source)
                    self.current = e.source if kind else None
                    self.callback(kind, self.current)
                elif e.source == self.current:
                    self._gone()
            elif self.current is not None:
                if e.type.startswith("window:deactivate"):
                    if e.source.get_process_id() == self.current.get_process_id():
                        self._gone()
                elif e.source == self.current:
                    self._gone()
        except GLib.Error:
            self._gone()

    def _gone(self):
        self.current = None
        self.callback(None, None)

    def current_has(self, x, y):
        """Is this point of the screen inside the selected text box?"""
        try:
            c = self.current and self.current.get_component_iface()
            return bool(c and c.contains(x, y, Atspi.CoordType.SCREEN))
        except GLib.Error:
            return False
