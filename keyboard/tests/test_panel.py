"""Run with: python3 -m unittest discover tests"""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from mint_keyboard import panel  # noqa: E402

LISTING = """/panels                                [1]
/panels/panel-1/icon-size              0
/panels/panel-1/plugin-ids             [16,3,8,13]
/panels/panel-1/size                   29
/panels/panel-2/size                   48
/plugins/plugin-13                     clock
/plugins/plugin-13/digital-time-font   Sans Bold 14
/plugins/plugin-16                     pager
/plugins/plugin-3                      docklike
/plugins/plugin-8                      systray
/plugins/plugin-8/icon-size            22
/plugins/plugin-8/square-icons         true
"""
VERTICAL = {"name": "eDP-1", "area": (1280, 1920, 0, 0)}
HORIZONTAL = {"name": "eDP-1", "area": (1920, 1280, 0, 0)}


class Changes(unittest.TestCase):
    def changes(self, listing=LISTING):
        return panel.vertical_changes(panel.parse(listing), "eDP-1")

    def test_panel_and_parts_get_smaller(self):
        self.assertEqual(self.changes(), {
            "/panels/panel-1/size": ("uint", "29", 25),
            "/panels/panel-1/icon-size": ("uint", "0", 20),
            "/plugins/plugin-13/digital-time-font": ("string", "Sans Bold 14", "Sans Bold 11"),
            "/plugins/plugin-16/rows": ("uint", None, 2),
            "/plugins/plugin-8/square-icons": ("bool", "true", "false"),
            "/plugins/plugin-8/icon-size": ("int", "22", 16)})

    def test_tray_that_is_small_already(self):
        listing = LISTING.replace("            22", "            0").replace("true", "false")
        self.assertFalse([prop for prop in self.changes(listing) if "plugin-8" in prop])

    def test_side_panels_and_other_screens_are_left_alone(self):
        self.assertEqual(self.changes(LISTING + "/panels/panel-1/mode  1\n"), {})
        self.assertEqual(self.changes(LISTING + "/panels/panel-1/output-name  HDMI-1\n"), {})

    def test_font_without_a_size(self):
        self.assertIsNone(panel.smaller_font("Sans Bold"))


class Turning(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dock = os.path.join(folder.name, "docklike-3.rc")
        self.calls = []
        self.works = True
        for name, value in (("BACKUP", os.path.join(folder.name, "new", "panel.json")),
                            ("OLD_BACKUP", os.path.join(folder.name, "old.json")),
                            ("DOCKLIKE", os.path.join(folder.name, "docklike-{}.rc")),
                            ("run", self.run_command)):
            patch = mock.patch.object(panel, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def run_command(self, *command):
        if command[-1] == "-lv":
            return LISTING
        self.calls.append(command)
        return "" if self.works else None

    def sets(self):
        return {c[4]: c[-1] for c in self.calls if c[0] == "xfconf-query"}

    def test_there_and_back(self):
        panel.Panel().fit(VERTICAL)
        count = len(self.calls)
        panel.Panel().fit(VERTICAL)     # shrinks only once
        self.assertEqual(len(self.calls), count)
        self.calls.clear()
        panel.Panel().fit(HORIZONTAL)
        self.assertEqual(self.sets(), {
            "/panels/panel-1/size": "29", "/panels/panel-1/icon-size": "0",
            "/plugins/plugin-13/digital-time-font": "Sans Bold 14",
            "/plugins/plugin-16/rows": "-r",
            "/plugins/plugin-8/square-icons": "true", "/plugins/plugin-8/icon-size": "22"})
        self.assertFalse(os.path.exists(panel.BACKUP))

    def test_backup_stays_until_it_is_put_back(self):
        panel.Panel().fit(VERTICAL)
        self.works = False
        panel.Panel().fit(HORIZONTAL)
        self.assertTrue(os.path.exists(panel.BACKUP))

    def dock_after(self, text):
        with open(self.dock, "w") as file:
            file.write(text)
        panel.Panel().fit(VERTICAL)
        with open(self.dock) as file:
            return file.read()

    def test_docklike_icons_are_freed_when_nothing_changes_in_horizontal(self):
        self.assertEqual(self.dock_after("[user]\nforceIconSize=true\niconSize=24\n"),
                         "[user]\nforceIconSize=false\niconSize=24\n")
        self.assertIn(("xfce4-panel", "--restart"), self.calls)

    def test_panel_is_started_only_when_it_did_not_come_back(self):
        with mock.patch.object(panel.subprocess, "Popen") as start:
            panel.Panel.start_if_gone()
            start.assert_not_called()
            self.works = False
            panel.Panel.start_if_gone()
            start.assert_called_once()

    def test_another_forced_docklike_size_is_kept(self):
        text = "[user]\nforceIconSize=true\niconSize=32\n"
        self.assertEqual(self.dock_after(text), text)
        self.assertNotIn(("xfce4-panel", "--restart"), self.calls)


if __name__ == "__main__":
    unittest.main()
