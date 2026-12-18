#!/usr/bin/env bash
# Build a portable AppImage from the PyInstaller bundle.
set -euo pipefail
cd "$(dirname "$0")/.."

APP_NAME="CLIPS-GUI"
WORK_DIR=".appimage"
APPDIR="$WORK_DIR/$APP_NAME.AppDir"
TOOL="$WORK_DIR/tools/appimagetool-x86_64.AppImage"
OUTPUT="dist/$APP_NAME-x86_64.AppImage"

if [[ ! -x "dist/clips-gui/clips-gui" ]]; then
    echo "No PyInstaller bundle found. Run scripts/build.sh first." >&2
    exit 1
fi

if [[ ! -x "$TOOL" ]]; then
    mkdir -p "$WORK_DIR/tools"
    echo "Downloading appimagetool..."
    curl -fsSL -o "$TOOL" \
        "https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage"
    chmod +x "$TOOL"
fi

rm -rf "$APPDIR"
mkdir -p "$APPDIR/usr/bin" "$APPDIR/usr/lib" \
    "$APPDIR/usr/share/icons/hicolor/scalable/apps"

# Payload: the whole PyInstaller onedir bundle plus a launcher in usr/bin.
cp -a dist/clips-gui "$APPDIR/usr/lib/clips-gui"
ln -s ../lib/clips-gui/clips-gui "$APPDIR/usr/bin/clips-gui"

# Icon: SVG for the icon theme, PNG for the AppImage root/.DirIcon.
cp src/clips_gui/resources/clips-gui.svg "$APPDIR/clips-gui.svg"
cp src/clips_gui/resources/clips-gui.svg \
    "$APPDIR/usr/share/icons/hicolor/scalable/apps/clips-gui.svg"
python3 scripts/svg_to_png.py src/clips_gui/resources/clips-gui.svg \
    "$APPDIR/clips-gui.png" 256
cp "$APPDIR/clips-gui.png" "$APPDIR/.DirIcon"

# Desktop entry at the AppDir root (required by the AppImage spec).
cp packaging/clips-gui.desktop "$APPDIR/clips-gui.desktop"

cat > "$APPDIR/AppRun" <<'APPRUN'
#!/bin/sh
HERE="$(dirname "$(readlink -f "$0")")"
exec "$HERE/usr/bin/clips-gui" "$@"
APPRUN
chmod +x "$APPDIR/AppRun"

# APPIMAGE_EXTRACT_AND_RUN avoids requiring FUSE just to run appimagetool.
ARCH=x86_64 APPIMAGE_EXTRACT_AND_RUN=1 "$TOOL" --no-appstream "$APPDIR" "$OUTPUT"

echo
echo "Built: $OUTPUT"
echo "Run it directly (no install needed), or keep using scripts/install_desktop.sh"
echo "for a menu entry with the unpacked bundle."
