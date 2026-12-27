# -*- mode: python ; coding: utf-8 -*-
# Spec-файл PyInstaller для YAMBuddy.
#
# Сборка из Windows (PowerShell / cmd), из корня репозитория:
#   py -m pip install pyinstaller
#   py -m PyInstaller --noconfirm YAMBuddy.spec
# Готовый файл: dist\YAMBuddy.exe

from pathlib import Path

ROOT = Path(SPECPATH)  # каталог, где лежит этот spec

block_cipher = None

a = Analysis(
    [str(ROOT / "launcher.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=[(str(ROOT / "yambuddy" / "static"), "yambuddy/static")],
    hiddenimports=[
        "uvicorn.logging",
        "uvicorn.loops.auto",
        "uvicorn.protocols.http.auto",
        "uvicorn.protocols.websockets.auto",
        "uvicorn.lifespan.on",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="YAMBuddy",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    # icon="icon.ico",
)
