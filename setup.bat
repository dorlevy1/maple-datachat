@echo off
cd /d "%~dp0"
set LOG=%~dp0setup.log
echo === setup %date% %time% === > "%LOG%"
set PYEXE=
for %%V in (3.12 3.11) do (
  if not defined PYEXE (
    py -%%V -c "import sys" >nul 2>&1 && set PYEXE=py -%%V
  )
)
if not defined PYEXE (
  echo Python 3.12 not found, installing with winget... >> "%LOG%"
  winget install -e --id Python.Python.3.12 --scope user --silent --accept-package-agreements --accept-source-agreements >> "%LOG%" 2>&1
  set "PYEXE=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
)
echo PYEXE=%PYEXE% >> "%LOG%"
if not exist .venv\Scripts\python.exe (
  %PYEXE% -m venv .venv >> "%LOG%" 2>&1
)
rem leftovers of an interrupted pip upgrade
for /d %%D in (".venv\Lib\site-packages\~*") do rmdir /s /q "%%D"
.venv\Scripts\python -m pip install --disable-pip-version-check -r requirements.txt >> "%LOG%" 2>&1
if errorlevel 1 (
  echo === PIP FAILED === >> "%LOG%"
  exit /b 1
)
rem window capture (reads the game even when another window covers it).
rem --no-deps: it asks for opencv-python, we already ship opencv-headless
.venv\Scripts\python -m pip install --disable-pip-version-check --no-deps windows-capture==2.0.1 >> "%LOG%" 2>&1
if errorlevel 1 echo === windows-capture not installed, screen capture fallback === >> "%LOG%"
echo === pip done === >> "%LOG%"
.venv\Scripts\python -m pytest -q tests >> "%LOG%" 2>&1
.venv\Scripts\python -c "from rapidocr import RapidOCR; RapidOCR(); print('OCR models ready')" >> "%LOG%" 2>&1
if errorlevel 1 (
  echo === OCR INIT FAILED === >> "%LOG%"
  exit /b 1
)
echo === SETUP COMPLETE === >> "%LOG%"
start "" .venv\Scripts\pythonw.exe main.py
