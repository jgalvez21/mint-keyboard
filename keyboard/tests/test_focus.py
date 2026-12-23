"""Run with: python3 -m unittest discover tests"""
import os
import subprocess
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from mint_keyboard import focus  # noqa: E402


class Menus(unittest.TestCase):
    def check(self, name):
        process = subprocess.Popen([sys.executable, "-c", "input()", name], stdin=subprocess.PIPE)
        try:
            return focus.in_menu(mock.Mock(get_process_id=lambda: process.pid))
        finally:
            process.communicate(b"\n")

    def test_the_panel_and_its_helpers_are_menus(self):
        self.assertTrue(self.check("xfce4-panel"))
        self.assertTrue(self.check("/usr/lib/x86_64-linux-gnu/xfce4/panel/wrapper-2.0"))

    def test_other_programs_are_not(self):
        self.assertFalse(self.check("firefox"))

    def test_a_program_that_is_gone(self):
        self.assertFalse(focus.in_menu(mock.Mock(get_process_id=lambda: 2 ** 30)))


if __name__ == "__main__":
    unittest.main()
