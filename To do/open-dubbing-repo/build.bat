@echo off
rem Builds OpenDubbing.exe on Windows. Double-click this file, or run it from a terminal.
rem Extra options are passed through, for example:  build.bat -Full
setlocal
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\build_windows.ps1" %*
set RC=%ERRORLEVEL%
echo.
if %RC%==0 (echo Build finished. Your files are in dist\release.) else (echo Build FAILED. Scroll up for the reason.)
pause
exit /b %RC%
