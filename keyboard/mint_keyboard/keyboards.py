"""Finds physical keyboards that can be plugged in or detached."""
import re

DEVICES = "/proc/bus/input/devices"
LETTERS = sum(1 << key for keys in (range(16, 26), range(30, 39), range(44, 51)) for key in keys)
USB, BLUETOOTH, I2C = 0x03, 0x05, 0x18


def read(path=None):
    """[(name, bus, True if it can be detached)] of everything that has all the letters.

    Power, volume and hotkey buttons also count as keyboards for Linux, but have no letters.
    The PS/2 keyboard is listed on many tablets with nothing attached, so it proves nothing,
    and neither do the keyboards that programs make up (/devices/virtual/input/).
    """
    found = []
    try:
        with open(path or DEVICES, encoding="utf-8", errors="replace") as file:
            blocks = file.read().split("\n\n")
    except OSError:
        return found
    for block in blocks:
        bus = re.search(r"^I: Bus=([0-9a-f]+)", block, re.M)
        name = re.search(r'^N: Name="(.*)"', block, re.M)
        keys = re.search(r"^B: KEY=.*?([0-9a-f]+)\s*$", block, re.M)     # the last word has the first keys
        if bus and name and keys and int(keys[1], 16) & LETTERS == LETTERS:
            number = int(bus[1], 16)
            found.append((name[1], number, number in (USB, BLUETOOTH, I2C)
                          and "/devices/virtual/input/" not in block))
    return found


def attached():
    """The name of a connected physical keyboard, or None."""
    return next((name for name, _, real in read() if real), None)
