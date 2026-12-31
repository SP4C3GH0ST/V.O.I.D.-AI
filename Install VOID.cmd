@echo off
rem Double-click to install V.O.I.D. on this PC. Windows marks files from a downloaded ZIP; the first line clears that
rem mark for V.O.I.D.'s own scripts, so the normal script rules of Windows stay as they are.
cd /d "%~dp0"
powershell -NoProfile -Command "Get-ChildItem -LiteralPath 'scripts' -Filter *.ps1 | Unblock-File"
powershell -NoProfile -ExecutionPolicy RemoteSigned -File "scripts\install.ps1" %*
echo.
pause
