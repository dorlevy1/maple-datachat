@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  call setup.bat
  exit /b
)
rem use the same settings, history and game data as the installed Data Chat
set "DATACHAT_HOME=%LOCALAPPDATA%\Data Chat"
start "" .venv\Scripts\pythonw.exe main.py %*
