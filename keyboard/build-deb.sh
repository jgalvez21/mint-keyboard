#!/bin/sh
# Builds dist/mint-keyboard_VERSION_all.deb. Needs only dpkg-deb.
set -eu
umask 022
cd "$(dirname "$0")"
VERSION=${1:-1.0.0}
ROOT=$(mktemp -d)
trap 'rm -rf "$ROOT"' EXIT
chmod 755 "$ROOT"
APP="$ROOT/usr/share/mint-keyboard/mint_keyboard"
install -d "$APP/data" "$APP/icons" "$ROOT/DEBIAN" ../dist
install -m644 mint_keyboard/*.py "$APP/"
install -m644 mint_keyboard/data/*.txt "$APP/data/"
install -m644 mint_keyboard/icons/*.svg "$APP/icons/"
install -Dm755 packaging/mint-keyboard.sh "$ROOT/usr/bin/mint-keyboard"
install -Dm644 packaging/mint-keyboard.desktop "$ROOT/usr/share/applications/mint-keyboard.desktop"
install -Dm644 packaging/autostart.desktop "$ROOT/etc/xdg/autostart/mint-keyboard.desktop"
install -Dm644 packaging/mint-keyboard.svg "$ROOT/usr/share/icons/hicolor/scalable/apps/mint-keyboard.svg"
install -Dm644 packaging/mint-keyboard-symbolic.svg "$ROOT/usr/share/icons/hicolor/symbolic/apps/mint-keyboard-symbolic.svg"
install -m755 packaging/postinst packaging/prerm "$ROOT/DEBIAN/"
echo /etc/xdg/autostart/mint-keyboard.desktop > "$ROOT/DEBIAN/conffiles"
cat > "$ROOT/DEBIAN/control" <<EOF
Package: mint-keyboard
Version: $VERSION
Section: utils
Priority: optional
Architecture: all
Depends: python3 (>= 3.10), python3-gi, gir1.2-gtk-3.0, gir1.2-atspi-2.0, at-spi2-core, librsvg2-common, libx11-6, libxi6, libxtst6, libhunspell-1.7-0, hunspell-en-us, hunspell-es, gir1.2-xapp-1.0, iio-sensor-proxy, xinput, x11-xserver-utils, xfconf, procps
Conflicts: mint-rotate
Replaces: mint-rotate
Maintainer: jgalvez21 <105711247+jgalvez21@users.noreply.github.com>
Homepage: https://github.com/jgalvez21/mint-keyboard
Description: On-screen keyboard and screen rotation for Linux Mint Xfce tablets
 Opens when a text box is tapped, follows the desktop theme, suggests and
 corrects words in English and Spanish, and minimizes to a small round button.
 Also turns the screen with the motion sensor, or keeps it horizontal or vertical.
EOF
dpkg-deb --root-owner-group --build "$ROOT" "../dist/mint-keyboard_${VERSION}_all.deb"
