#!/usr/bin/env bash
# Install the built bundle for the current user (app menu + CLI launcher).
set -euo pipefail
cd "$(dirname "$0")/.."

APP_DIR="${HOME}/.local/share/clips-gui"
BIN_DIR="${HOME}/.local/bin"
ICON_DIR="${HOME}/.local/share/icons/hicolor/scalable/apps"
DESKTOP_DIR="${HOME}/.local/share/applications"

if [[ ! -x "dist/clips-gui/clips-gui" ]]; then
    echo "No build found. Run scripts/build.sh first." >&2
    exit 1
fi

mkdir -p "$APP_DIR" "$BIN_DIR" "$ICON_DIR" "$DESKTOP_DIR"
rm -rf "$APP_DIR"
cp -a dist/clips-gui/. "$APP_DIR/"

ln -sf "$APP_DIR/clips-gui" "$BIN_DIR/clips-gui"
cp src/clips_gui/resources/clips-gui.svg "$ICON_DIR/clips-gui.svg"
sed "s|^Exec=clips-gui$|Exec=${BIN_DIR}/clips-gui|" packaging/clips-gui.desktop \
    > "$DESKTOP_DIR/clips-gui.desktop"

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$DESKTOP_DIR" || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -f -t "${HOME}/.local/share/icons/hicolor" >/dev/null 2>&1 || true
fi

echo "Installed."
echo "  App:      ${BIN_DIR}/clips-gui"
echo "  Menu:     'CLIPS GUI' in your application launcher"
