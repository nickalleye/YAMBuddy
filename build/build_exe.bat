@echo off
rem Build YAMBuddy.exe via build\YAMBuddy.spec (Windows).
rem Run from anywhere: build\build_exe.bat
rem Output: dist\YAMBuddy.exe and dist\YAMBuddy-v<version>.zip (in repo root)
rem Version is read from yambuddy\__init__.py.
setlocal
for %%I in ("%~dp0..") do set "ROOT=%%~fI"
cd /d "%ROOT%"

if exist "%ROOT%\.venv\Scripts\python.exe" (
    set "PYTHON=%ROOT%\.venv\Scripts\python.exe"
) else (
    set "PYTHON=py"
)

"%PYTHON%" -m pip install -q -e "%ROOT%" pyinstaller || exit /b 1
"%PYTHON%" -m PyInstaller --noconfirm --distpath "%ROOT%\dist" --workpath "%ROOT%\build\pyinstaller" "%ROOT%\build\YAMBuddy.spec" || exit /b 1

for /f "delims=" %%v in ('%PYTHON% -c "import yambuddy; print(yambuddy.__version__)"') do set "VERSION=%%v"

set "ARCHIVE=dist\YAMBuddy-v%VERSION%.zip"
set "STAGE=dist\YAMBuddy"
if exist "%STAGE%" rmdir /s /q "%STAGE%"
mkdir "%STAGE%" && copy /y "dist\YAMBuddy.exe" "%STAGE%\YAMBuddy.exe" >nul || exit /b 1
copy /y "readme.txt" "%STAGE%\readme.txt" >nul || exit /b 1
if exist "%ARCHIVE%" del /q "%ARCHIVE%"
"%PYTHON%" -c "import sys, zipfile, os; z = zipfile.ZipFile(sys.argv[1], 'w', zipfile.ZIP_DEFLATED); [z.write(os.path.join(sys.argv[2], n), os.path.join('YAMBuddy', n)) for n in ('YAMBuddy.exe', 'readme.txt')]; z.close()" "%ARCHIVE%" "%STAGE%" || exit /b 1

echo Done: dist\YAMBuddy.exe
echo Staged: dist\YAMBuddy\YAMBuddy.exe, dist\YAMBuddy\readme.txt
echo Zip:  %ARCHIVE%
endlocal
