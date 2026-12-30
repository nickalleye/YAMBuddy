# -*- mode: python -*-
# Spec-файл PyInstaller для YAMBuddy (Windows).
#
# Каноничная сборка (Windows):
#   .\build\build_exe.bat    (PowerShell)
#   build\build_exe.bat      (cmd)
#   -> dist\YAMBuddy\YAMBuddy.exe + dist\YAMBuddy-v<версия>.zip
#
# Эквивалент в git-bash / WSL (там, где доступен bash):
#   ./build/build_exe.sh
#
# Скрипты сами вызывают PyInstaller с этим spec и запускаются из любой папки.
#
# Сам spec напрямую (py -m PyInstaller --noconfirm build\YAMBuddy.spec) не используйте:
# он соберёт только dist\YAMBuddy.exe и не создаст zip.
#
# В архив exe попадает внутри папки YAMBuddy: YAMBuddy\YAMBuddy.exe
#
# Версия берётся из yambuddy/__init__.py (__version__).

import os
from pathlib import Path

# Analysis, PYZ и EXE PyInstaller подставляет сам при выполнении spec.
# Импорт ниже нужен только для подсказок редактора и подавлен от проверки:
# без установленного PyInstaller Zed ругался на неизвестные модули.
from PyInstaller.building.api import EXE, PYZ  # type: ignore[import-not-found]
from PyInstaller.building.build_main import Analysis  # type: ignore[import-not-found]

BUILD_DIR = Path(globals().get("SPECPATH") or os.getcwd())  # каталог build/ с этим spec
ROOT = BUILD_DIR.parent  # корень репозитория

block_cipher = None

a = Analysis(
    [str(BUILD_DIR / "launcher.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=[
        (str(ROOT / "yambuddy" / "static"), "yambuddy/static"),
        (str(ROOT / "assets"), "assets"),
    ],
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
    icon=str(ROOT / "assets" / "YAMB.ico"),
)
