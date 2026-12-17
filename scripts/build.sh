#!/usr/bin/env bash
# Build the desktop bundle with PyInstaller (onedir).
set -euo pipefail
cd "$(dirname "$0")/.."

python3 -m PyInstaller --noconfirm --clean --workpath .pyinstaller packaging/clips-gui.spec

echo
echo "Built: dist/clips-gui/clips-gui"
echo "Install with: scripts/install_desktop.sh"
