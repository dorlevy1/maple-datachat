@echo off
rem Connect Data Chat to Claude Desktop (one time). Needs setup.bat to have run.
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo Run setup.bat first.
  pause
  exit /b 1
)
echo Installing the MCP library...
.venv\Scripts\python.exe -m pip install --disable-pip-version-check -q "mcp>=1.26" || goto fail
echo Checking the server starts...
.venv\Scripts\python.exe -c "import mcp_server; print('server OK:', len(mcp_server.mcp._tool_manager.list_tools()) if hasattr(mcp_server.mcp, '_tool_manager') else 'ok')" || goto fail
.venv\Scripts\python.exe tools\connect_claude.py || goto fail
pause
exit /b 0
:fail
echo.
echo Something failed above. Send me a screenshot of this window.
pause
exit /b 1
