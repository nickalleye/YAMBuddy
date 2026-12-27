#!/usr/bin/env bash
# Сборка через spec-файл (YAMBuddy.spec).
# PyInstaller собирает бинарник под ту ОС, на которой запущен:
#   на Windows — YAMBuddy.exe, на Linux — ELF-файл.
# Для построения настоящего .exe на Linux нужен Wine с Windows-Python.
# Команда для Windows (PowerShell / cmd), из корня репозитория:
#   py -m pip install pyinstaller
#   py -m PyInstaller --noconfirm YAMBuddy.spec
set -euo pipefail
cd "$(dirname "$0")"

python -m pip install -q -e . pyinstaller
python -m PyInstaller --noconfirm YAMBuddy.spec
