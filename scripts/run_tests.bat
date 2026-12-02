@echo off
rem Installs the test packages and runs the whole test suite.
cd /d "%~dp0.."
call .venv\Scripts\activate
pip install -r requirements-dev.txt
python -m pytest
pause
