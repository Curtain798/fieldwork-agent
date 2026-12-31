@echo off
setlocal
cd /d "%~dp0"
where python.exe >nul 2>nul
if errorlevel 1 (
  py -3 -m fieldwork serve --port 0 --open
) else (
  python -m fieldwork serve --port 0 --open
)
if errorlevel 1 pause
