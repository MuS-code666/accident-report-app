@echo off
rem Run the setup with Python 3.12 (double-click this file)
cd /d "%~dp0"
py -3.12 setup_app.py %*
pause
