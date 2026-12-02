@echo off
cd /d "%~dp0"
rem Server-side refusal check: event time -3600 s must give INVALID_INPUT and no start_run.
.venv\Scripts\python.exe -u -m scripts.smoke_client --negative
pause
