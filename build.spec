# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec for a single-file portable executable.
#
# Build:
#   pip install pyinstaller
#   pyinstaller build.spec
#
# Output:  dist/duplicate-folder-finder   (Linux)
#          dist/duplicate-folder-finder.exe  (Windows)

a = Analysis(
    ["main.py"],
    pathex=["."],
    binaries=[],
    datas=[],
    hiddenimports=[
        "xxhash",
        "PySide6.QtXml",
        "PySide6.QtPrintSupport",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "numpy", "scipy"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="duplicate-folder-finder",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,       # No terminal window on Windows
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
