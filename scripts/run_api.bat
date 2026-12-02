@echo off
rem Starts the CyberGuard AI API. Run scripts\run_dashboard.bat in a second window.
cd /d "%~dp0.."
call .venv\Scripts\activate
uvicorn backend.main:app --host 127.0.0.1 --port 8000
