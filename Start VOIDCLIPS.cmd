@echo off
cd /d "%~dp0"
if not exist ".tools\venv\Scripts\python.exe" (
  echo The local runtime is missing. See README.md.
  pause
  exit /b 1
)
".tools\venv\Scripts\python.exe" -m studio.server --open
if errorlevel 1 pause
