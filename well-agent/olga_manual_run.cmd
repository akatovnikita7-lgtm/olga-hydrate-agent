@echo off
cd /d "%~dp0"
rem Run OLGA once OUTSIDE MCP and LLM on a fresh copy of the model (guide p.11, step 3).
rem Settings come from .env (OLGA_*). A report is written to runs\manual_<time>\manual_run_report.json
.venv\Scripts\python.exe -m scripts.olga_manual_run %*
pause
