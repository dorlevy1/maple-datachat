@echo off
rem Builds dist\DataChat-Setup-<version>.exe: compiles Data Chat with Nuitka,
rem packs it, then compiles the installer around it. Log: build.log
setlocal
cd /d "%~dp0"
set LOG=%~dp0build.log
set PY=.venv\Scripts\python.exe
set VER=0.9.3
echo === build %date% %time% === > "%LOG%"
if not exist %PY% (
  echo no .venv: run setup.bat first >> "%LOG%"
  exit /b 1
)
echo [1/5] build tools >> "%LOG%"
%PY% -m pip install --disable-pip-version-check -U nuitka zstandard ordered-set >> "%LOG%" 2>&1 || goto fail
echo [2/5] game data shipped with the program >> "%LOG%"
if not exist assets\gamedata mkdir assets\gamedata
copy /y data\gamedata\*.json assets\gamedata\ >> "%LOG%" 2>&1
if exist assets\gamedata\drops_live.json del /q assets\gamedata\drops_live.json
echo [3/5] compiling Data Chat, this takes a while >> "%LOG%"
%PY% -m nuitka main.py --standalone --mingw64 --assume-yes-for-downloads --enable-plugin=pyside6 --windows-console-mode=disable --windows-icon-from-ico=assets\icon.ico --include-data-dir=assets=assets --include-package=rapidocr --include-package-data=rapidocr --include-module=onnxruntime --include-package=onnxruntime.capi --nofollow-import-to=pytest,_pytest,tkinter,rapidocr.inference_engine.openvino,rapidocr.inference_engine.paddle,rapidocr.inference_engine.pytorch,rapidocr.inference_engine.mnn,rapidocr.inference_engine.tensorrt --output-dir=build --output-filename=DataChat.exe --file-description="Data Chat" --company-name="Dor Levy" --product-name="Data Chat" --file-version=%VER% --product-version=%VER% --copyright="Dor Levy" >> "%LOG%" 2>&1 || goto fail
echo [3b] self-test of the compiled program >> "%LOG%"
if exist build\selftest-home rmdir /s /q build\selftest-home
set DATACHAT_HOME=%~dp0build\selftest-home
start "" /wait build\main.dist\DataChat.exe --selftest build\selftest.json
set SELFTEST=%errorlevel%
set DATACHAT_HOME=
type build\selftest.json >> "%LOG%"
if not "%SELFTEST%"=="0" goto fail
echo [4/5] packing >> "%LOG%"
%PY% tools\make_payload.py build\main.dist build\payload.zip >> "%LOG%" 2>&1 || goto fail
echo [5/5] compiling setup.exe >> "%LOG%"
%PY% -m nuitka installer\setup_main.py --onefile --mingw64 --assume-yes-for-downloads --enable-plugin=pyside6 --windows-console-mode=disable --windows-icon-from-ico=assets\icon.ico --onefile-windows-splash-screen-image=installer\splash.png --include-data-files=build\payload.zip=payload.zip --include-data-dir=assets\fonts=assets\fonts --include-data-files=assets\icon.png=assets\icon.png --nofollow-import-to=numpy,cv2,mss,rapidocr,onnxruntime,windows_capture,rapidfuzz,pytest,tkinter --output-dir=build --output-filename=DataChat-Setup-%VER%.exe --file-description="Data Chat Setup" --company-name="Dor Levy" --product-name="Data Chat" --file-version=%VER% --product-version=%VER% --copyright="Dor Levy" >> "%LOG%" 2>&1 || goto fail
if not exist dist mkdir dist
copy /y build\DataChat-Setup-%VER%.exe dist\ >> "%LOG%"
echo === BUILD OK === >> "%LOG%"
exit /b 0
:fail
echo === BUILD FAILED === >> "%LOG%"
exit /b 1
