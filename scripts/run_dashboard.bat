@echo off
rem Starts the CyberGuard AI dashboard. The API must already be running.
cd /d "%~dp0.."
call .venv\Scripts\activate
streamlit run frontend\dashboard.py
