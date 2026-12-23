"""Run with: python3 -m unittest discover -s tests"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from mint_keyboard import rotation as mr  # noqa: E402

XRANDR = """Screen 0: minimum 320 x 200, current {size}, maximum 16384 x 16384
eDP-1 connected {edp} (normal left inverted right x axis y axis) 254mm x 169mm
   1920x1280     60.00*+
DP-1 disconnected (normal left inverted right x axis y axis)
{more}"""


def point(matrix, x, y):
    return (matrix[0] * x + matrix[1] * y + matrix[2],
            matrix[3] * x + matrix[4] * y + matrix[5])


class Xrandr(unittest.TestCase):
    def test_normal_and_rotated(self):
        desktop, outputs = mr.parse_xrandr(XRANDR.format(
            size="1920 x 1280", edp="primary 1920x1280+0+0", more=""))
        self.assertEqual(desktop, (1920, 1280))
        self.assertEqual(outputs, [{"name": "eDP-1", "primary": True,
                                    "area": (1920, 1280, 0, 0), "rotation": "normal"}])
        _, outputs = mr.parse_xrandr(XRANDR.format(
            size="1280 x 1920", edp="primary 1280x1920+0+0 left", more=""))
        self.assertEqual(outputs[0]["rotation"], "left")

    def test_builtin_wins_over_external_primary(self):
        _, outputs = mr.parse_xrandr(XRANDR.format(
            size="3840 x 1280", edp="1920x1280+0+0",
            more="HDMI-1 connected primary 1920x1080+1920+0 (normal left) 1mm x 1mm\n"))
        self.assertEqual(mr.pick_builtin(outputs)["name"], "eDP-1")

    def test_builtin_switched_off(self):
        _, outputs = mr.parse_xrandr("eDP-1 connected (normal left inverted)\n")
        self.assertIsNone(outputs[0]["area"])
        self.assertIsNone(mr.pick_builtin(outputs))


class Touch(unittest.TestCase):
    """The panel's own top-left corner must land where the picture put it."""

    def corner(self, rotation, area=(1, 1, 0, 0), desktop=(1, 1)):
        return point(mr.touch_matrix(rotation, area, desktop), 0, 0)

    def test_corners(self):
        self.assertEqual(self.corner("normal"), (0, 0))
        self.assertEqual(self.corner("inverted"), (1, 1))
        # Picture turned left (anticlockwise): panel top-left shows its top-right.
        self.assertEqual(self.corner("left"), (1, 0))
        self.assertEqual(self.corner("right"), (0, 1))

    def test_with_second_monitor(self):
        matrix = mr.touch_matrix("left", (1280, 1920, 1920, 0), (3200, 1920))
        x, y = point(matrix, 1, 1)
        self.assertAlmostEqual(x * 3200, 1920)
        self.assertAlmostEqual(y * 1920, 1920)

    def test_only_on_screen_devices(self):
        with tempfile.TemporaryDirectory() as root:
            for node, bits in (("event1", "2"), ("event2", "5"), ("event3", "0 3")):
                folder = f"{root}/class/input/{node}/device"
                os.makedirs(folder)
                with open(f"{folder}/properties", "w") as file:
                    file.write(bits + "\n")
            found = [mr.is_direct(f"/dev/input/event{n}", root) for n in (1, 2, 3, 4)]
        self.assertEqual(found, [True, False, True, False])


class PanelSizes(unittest.TestCase):
    def test_puts_back_sizes_saved_by_the_old_tool(self):
        from unittest import mock
        from mint_keyboard import panel
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "panel.json")
            with open(path, "w") as file:
                file.write('{"/panels/panel-1/size": 29, "/panels/panel-1/icon-size": null}')
            with mock.patch.object(panel, "OLD_BACKUP", path), mock.patch.object(panel, "run", return_value="") as run:
                panel.Panel().fit({"name": "eDP-1", "area": (1920, 1280, 0, 0)})
                panel.Panel().fit({"name": "eDP-1", "area": (1920, 1280, 0, 0)})
            self.assertEqual([c.args[-1] for c in run.call_args_list], ["29", "-r"])
            self.assertFalse(os.path.exists(path))

    def test_kept_when_the_panel_cannot_be_reached(self):
        from unittest import mock
        from mint_keyboard import panel
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "panel.json")
            with open(path, "w") as file:
                file.write('{"/panels/panel-1/size": 29}')
            with mock.patch.object(panel, "OLD_BACKUP", path), mock.patch.object(panel, "run", return_value=None):
                panel.Panel().restore_old_sizes()
            self.assertTrue(os.path.exists(path))


class Lock(unittest.TestCase):
    def test_uses_the_way_it_is_held(self):
        self.assertEqual(mr.choose_locked_rotation("vertical", "auto", "normal", "left"), "left")

    def test_without_sensor(self):
        self.assertEqual(mr.choose_locked_rotation("vertical", "auto", "normal", None), "right")
        self.assertEqual(mr.choose_locked_rotation("horizontal", "vertical", "left", None), "normal")

    def test_again_flips(self):
        self.assertEqual(mr.choose_locked_rotation("vertical", "vertical", "right", "right"), "left")
        self.assertEqual(mr.choose_locked_rotation("horizontal", "horizontal", "inverted", None), "normal")


if __name__ == "__main__":
    unittest.main()
