@echo off
cd /d "%~dp0"
rem Full MCP chain WITHOUT LLM: manifest -> plan -> your "da" -> start_run -> status -> results.
rem Keep this window open until the run finishes: closing it stops OLGA on Windows.
.venv\Scripts\python.exe -u -m scripts.smoke_client --poll 10 %*
pause
