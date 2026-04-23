# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller-спецификация для SecureChat Desktop (Windows EXE)."""
from pathlib import Path

SPEC_DIR = Path(SPECPATH).resolve()

datas = [
    (str(SPEC_DIR / "assets" / "icon.ico"), "assets"),
    (str(SPEC_DIR / "src" / "utils" / "translations.json"), "src/utils"),
]

hiddenimports = [
    "customtkinter",
    "PIL._tkinter_finder",
    "websockets",
    "httpx",
    "plyer.platforms.win.notification",
]

a = Analysis(
    ["main.py"],
    pathex=[str(SPEC_DIR)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="SecureChat",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    icon=str(SPEC_DIR / "assets" / "icon.ico"),
)
