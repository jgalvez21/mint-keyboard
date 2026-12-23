# Mint Keyboard

An on-screen keyboard in English and Spanish, with screen rotation, for using a Linux Mint Xfce laptop as a tablet.
It is one program with one tray icon.

- Slides up when you tap a text box and slides away when you leave it. In the start menu it waits until you tap the search box.
- Stays closed while a physical keyboard is connected by USB or Bluetooth, and opens by itself again when you detach it.
  You can always open it by hand.
- Sits just above the taskbar. Maximized windows shrink to make room.
- Follows your desktop theme's colors and font, and adapts when the screen turns.
- Suggests words and corrects mistakes. Tap **↶** to undo a correction, and the keyboard remembers that word.
- Never corrects or remembers what you type in password boxes and terminals that identify themselves as such.
- Minimizes to a small round button that you can drag anywhere.
- Turns the screen with the motion sensor, or keeps it horizontal or vertical. Touch stays lined up with the picture.

## Install

Download the `.deb` file from [Releases](../../releases/latest), then run this in the folder it is in:

```bash
sudo apt install ./mint-keyboard_1.0.5_all.deb
```

Log out and back in. The keyboard then starts by itself at every login. Programs that were already open before the
keyboard started may need to be reopened before they report their text boxes.

This replaces the separate `mint-rotate` package: installing it removes that one and keeps its rotation setting.

## Use

| To do this | Do this |
| --- | --- |
| Switch language | Tap **EN** / **ES** |
| Type an accent | Hold the letter, slide to the accent, let go |
| Type a number | Hold a top-row letter, or tap **123** |
| Lock capitals | Tap shift twice |
| Copy, paste, arrows, Ctrl | Tap the cursor icon at the top left |
| Turn or lock the screen | Tap the tray icon, or the sliders icon, then **Auto**, **Horizontal** or **Vertical** |
| Stop it from opening by itself | Tap the tray icon, then turn off **Open the keyboard by itself** |
| Turn it the other way up | Tap **Horizontal** or **Vertical** again |
| Change settings or size | Tap the sliders icon |
| Minimize | Tap the arrow at the top right |

`mint-keyboard --toggle` shows or hides it, which is useful for a keyboard shortcut or a panel launcher.

## Limits

- It needs an X11 session, which is what Mint Xfce uses. It does not work on Wayland.
- It can only open by itself in programs that report their text boxes to the accessibility service. For the others, tap
  the round button. GridCraft's cells and Chromium-based programs are examples that may not report them.

- In vertical mode the panel gets a little smaller so that more fits, and horizontal mode gives it its own sizes back. A
  panel with many open programs can still be too long. If the Docklike plugin forces the same icon size it would pick by
  itself, that setting is turned off once, and the panel restarts for a moment.
- Some USB receivers for wireless mice look like a keyboard. If the keyboard never opens by itself, turn off **Stay closed
  with a real keyboard** in its settings.
- **Auto** needs a motion sensor that Linux supports. Without one, Horizontal and Vertical still work.

## Privacy

Nothing you type leaves the computer. Words it learns are kept in `~/.local/share/mint-keyboard/words.json`. You can
erase them from the keyboard's settings.

## Remove

If the program is running, removing it turns the screen back to horizontal and gives the panel its own sizes back. If you
closed it while the screen was vertical, open it again and choose **Horizontal** first.

```bash
sudo apt remove mint-keyboard
```

## Develop

The spelling tests need the `hunspell-en-us` package.

```bash
cd keyboard
python3 -m unittest discover -s tests
./build-deb.sh
```
