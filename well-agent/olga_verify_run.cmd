@echo off
cd /d "%~dp0"
rem Verify a finished run by its files. Drag a runs\run_... folder onto this file,
rem or run without arguments to check the latest run.
if "%~1"=="" (
  .venv\Scripts\python.exe -m scripts.verify_run --latest
) else (
  .venv\Scripts\python.exe -m scripts.verify_run %*
)
pause
