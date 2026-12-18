# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the CLIPS GUI desktop bundle (Linux, onedir)."""

from pathlib import Path

# SPECPATH is the directory containing this spec file (packaging/).
ROOT = Path(SPECPATH).resolve().parent

datas = [
    (str(ROOT / "src" / "clips_gui" / "resources"), "clips_gui/resources"),
    (str(ROOT / "src" / "clips_gui" / "translations"), "clips_gui/translations"),
]

a = Analysis(
    [str(ROOT / "packaging" / "clips_gui_entry.py")],
    pathex=[str(ROOT / "src")],
    binaries=[],
    datas=datas,
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="clips-gui",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="clips-gui",
)
