@echo off
rem Build YAMBuddy.exe via YAMBuddy.spec (Windows).
rem Run from the repo root: .\build_exe.bat
rem Output: dist\YAMBuddy.exe and dist\YAMBuddy-v<version>.zip
rem Version is read from yambuddy\__init__.py.
setlocal
cd /d "%~dp0"

if exist ".venv\Scripts\python.exe" (
    set "PYTHON=.venv\Scripts\python.exe"
) else (
    set "PYTHON=py"
)

"%PYTHON%" -m pip install -q -e . pyinstaller || exit /b 1
"%PYTHON%" -m PyInstaller --noconfirm YAMBuddy.spec || exit /b 1

for /f "delims=" %%v in ('%PYTHON% -c "import yambuddy; print(yambuddy.__version__)"') do set "VERSION=%%v"

set "ARCHIVE=dist\YAMBuddy-v%VERSION%.zip"
set "STAGE=dist\YAMBuddy"
if exist "%STAGE%" rmdir /s /q "%STAGE%"
mkdir "%STAGE%" && copy /y "dist\YAMBuddy.exe" "%STAGE%\YAMBuddy.exe" >nul || exit /b 1
if exist "%ARCHIVE%" del /q "%ARCHIVE%"
"%PYTHON%" -c "import sys, zipfile, os; z = zipfile.ZipFile(sys.argv[1], 'w', zipfile.ZIP_DEFLATED); z.write(sys.argv[2], os.path.join('YAMBuddy', 'YAMBuddy.exe')); z.close()" "%ARCHIVE%" "%STAGE%\YAMBuddy.exe" || exit /b 1

echo Done: dist\YAMBuddy.exe
echo Staged: dist\YAMBuddy\YAMBuddy.exe
echo Zip:  %ARCHIVE%
endlocal
