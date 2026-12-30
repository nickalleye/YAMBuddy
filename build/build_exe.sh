#!/usr/bin/env bash
# Сборка YAMBuddy.exe через build/YAMBuddy.spec (Windows).
# Запуск из любой папки: ./build/build_exe.sh
# Результат: dist/YAMBuddy.exe и dist/YAMBuddy-v<версия>.zip (в корне репозитория)
# Версия берётся из yambuddy/__init__.py.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

if [ -n "${PYTHON:-}" ]; then
  :
elif [ -x "$ROOT/.venv/Scripts/python.exe" ]; then
  PYTHON="$ROOT/.venv/Scripts/python.exe"
elif [ -x "$ROOT/.venv/bin/python" ]; then
  PYTHON="$ROOT/.venv/bin/python"
else
  PYTHON="python"
fi

"$PYTHON" -m pip install -q -e "$ROOT" pyinstaller
"$PYTHON" -m PyInstaller --noconfirm --distpath "$ROOT/dist" --workpath "$ROOT/build/pyinstaller" "$ROOT/build/YAMBuddy.spec"

VERSION="$("$PYTHON" -c 'import yambuddy; print(yambuddy.__version__)')"

ARCHIVE="dist/YAMBuddy-v${VERSION}.zip"
STAGE="dist/YAMBuddy"
rm -rf "$STAGE"
mkdir -p "$STAGE"
cp -f "dist/YAMBuddy.exe" "$STAGE/YAMBuddy.exe"
cp -f "readme.txt" "$STAGE/readme.txt"
rm -f "$ARCHIVE"
"$PYTHON" -c 'import sys, zipfile, os; z = zipfile.ZipFile(sys.argv[1], "w", zipfile.ZIP_DEFLATED); [z.write(os.path.join(sys.argv[2], n), os.path.join("YAMBuddy", n)) for n in ("YAMBuddy.exe", "readme.txt")]; z.close()' \
  "$ARCHIVE" "$STAGE"

echo "Готово: dist/YAMBuddy.exe"
echo "Папка:  $STAGE/YAMBuddy.exe, $STAGE/readme.txt"
echo "Архив:  $ARCHIVE"
