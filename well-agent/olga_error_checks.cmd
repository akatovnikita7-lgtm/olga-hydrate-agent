@echo off
cd /d "%~dp0"
rem Robustness check: 13 wrong requests to the OLGA MCP server, no LLM.
rem OLGA is NOT started. Report: logs\error_checks_<time>.md
.venv\Scripts\python.exe -u -m scripts.olga_error_checks %*
pause
