@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  py -3.12 -m venv .venv || goto fail
)
if not exist ".venv\ready-v23" (
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto fail
  echo 1 > ".venv\ready-v23"
)
".venv\Scripts\python.exe" run.py
if errorlevel 1 goto fail
exit /b
:fail
pause
exit /b 1
