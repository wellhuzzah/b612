@echo off
rem B-612 account admin: accounts, signed-in phones, passwords, two-step sign-in, backups.
rem Double-click it, or run it from a terminal on this machine. See app\admin.py.
cd /d "%~dp0"
venv\Scripts\python.exe -m app.admin
if errorlevel 1 pause
