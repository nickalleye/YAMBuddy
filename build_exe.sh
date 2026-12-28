#!/usr/bin/env bash
# Сборка через spec-файл (YAMBuddy.spec).
# PyInstaller собирает бинарник под ту ОС, на которой запущен:
#   на Windows — YAMBuddy.exe, на Linux — ELF-файл.
# Для построения настоящего .exe на Linux нужен Wine с Windows-Python.
# Команда для Windows (PowerShell / cmd), из корня репозитория:
#   py -m pip install pyinstaller
#   py -m PyInstaller --noconfirm YAMBuddy.spec
#
# Результат: dist/YAMBuddy.exe (или dist/YAMBuddy) и архив
# dist/YAMBuddy-v<версия>.zip. Версия берётся из yambuddy/__init__.py.
set -euo pipefail
cd "$(dirname "$0")"

PYTHON="${PYTHON:-}"
if [ -z "$PYTHON" ]; then
  if [ -x ".venv/Scripts/python.exe" ]; then
    PYTHON=".venv/Scripts/python.exe"
  elif [ -x ".venv/bin/python" ]; then
    PYTHON=".venv/bin/python"
  else
    PYTHON="python"
  fi
fi

"$PYTHON" -m pip install -q -e . pyinstaller
"$PYTHON" -m PyInstaller --noconfirm YAMBuddy.spec

VERSION="$("$PYTHON" -c 'import yambuddy; print(yambuddy.__version__)')"

# Имя собранного бинарника зависит от ОС
if [ -f "dist/YAMBuddy.exe" ]; then
  BINARY="dist/YAMBuddy.exe"
else
  BINARY="dist/YAMBuddy"
fi

ARCHIVE="dist/YAMBuddy-v${VERSION}.zip"
rm -f "$ARCHIVE"
"$PYTHON" -c 'import sys, zipfile; z = zipfile.ZipFile(sys.argv[1], "w", zipfile.ZIP_DEFLATED); z.write(sys.argv[2], sys.argv[3]); z.close()' \
  "$ARCHIVE" "$BINARY" "$(basename "$BINARY")"

echo "Готово: $BINARY"
echo "Архив:  $ARCHIVE"
