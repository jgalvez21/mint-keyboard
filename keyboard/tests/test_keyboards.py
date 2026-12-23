"""Run with: python3 -m unittest discover tests"""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from mint_keyboard import keyboards  # noqa: E402

ALL = "e080ffdf01cfffff fffffffffffffffe"


def device(bus, name, keys, path="/devices/pci0000:00/usb1/input/input9"):
    return (f'I: Bus={bus} Vendor=03f0 Product=0001 Version=0110\nN: Name="{name}"\nP: Phys=x\nS: Sysfs={path}\n'
            f"H: Handlers=sysrq kbd event9 \nB: EV=120013\nB: KEY={keys}\nB: LED=7\n\n")


POWER = device("0019", "Power Button", "8000 10000000000000 0")
HOTKEYS = device("0019", "HP WMI hotkeys", "40 0 0 8000 0 3f00")
PS2 = device("0011", "AT Translated Set 2 keyboard", ALL)


class Attached(unittest.TestCase):
    def check(self, *devices):
        with tempfile.NamedTemporaryFile("w") as file:
            file.write("".join(devices))
            file.flush()
            with mock.patch.object(keyboards, "DEVICES", file.name):
                return keyboards.attached()

    def test_tablet_alone(self):
        self.assertIsNone(self.check(POWER, HOTKEYS, PS2))

    def test_usb_and_bluetooth(self):
        self.assertEqual(self.check(POWER, PS2, device("0003", "HP Cover", ALL)), "HP Cover")
        self.assertEqual(self.check(device("0005", "K380", ALL, "/devices/virtual/misc/uhid/input/input9")), "K380")

    def test_media_keys_of_a_headset(self):
        self.assertIsNone(self.check(device("0003", "Headset", "c000000000000 0")))

    def test_keyboards_made_up_by_programs(self):
        self.assertIsNone(self.check(device("0003", "ydotoold", ALL, "/devices/virtual/input/input30")))

    def test_no_list(self):
        with mock.patch.object(keyboards, "DEVICES", "/nonexistent"):
            self.assertIsNone(keyboards.attached())


if __name__ == "__main__":
    unittest.main()
