@echo off
rem Voice Cloner - start the backend on this Windows PC and open the studio connected to it.
rem Double-click this file, or run:  start-windows.bat [extra options for "python -m voice_cloner api", e.g. --new-key]
rem Safe by default: listens on 127.0.0.1 only and protects the API with a pairing key. No administrator rights needed.
setlocal
cd /d "%~dp0"

net session >nul 2>&1
if %errorlevel%==0 (
  echo Note: you started this as Administrator. That is not needed - a normal double-click is enough.
)

rem 1. Find Python 3.10, 3.11 or 3.12 (the "py" launcher first, then "python" on PATH)
set "PY="
for %%V in (3.12 3.11 3.10) do (
  if not defined PY (
    py -%%V -c "import sys" >nul 2>&1 && set "PY=py -%%V"
  )
)
if not defined PY (
  python -c "import sys; sys.exit(0 if (3,10) <= sys.version_info[:2] <= (3,12) else 1)" >nul 2>&1 && set "PY=python"
)
if not defined PY (
  echo Python 3.10, 3.11 or 3.12 is needed ^(newer versions are not supported by the speech model yet^).
  echo Install Python 3.12 from https://www.python.org/downloads/windows/ ^(tick "Add python.exe to PATH"^),
  echo then double-click this file again.
  pause
  exit /b 1
)

rem 2. Private virtual environment in .venv (nothing is installed system-wide)
if not exist ".venv\Scripts\python.exe" (
  echo Creating .venv ...
  %PY% -m venv .venv
  if errorlevel 1 ( echo Could not create the virtual environment. & pause & exit /b 1 )
)
set "VPY=.venv\Scripts\python.exe"

rem 3. Install the requirements once (again only when requirements*.txt change)
set "HASH="
rem (VPY is a relative path without spaces, so it is left unquoted here: cmd /c would strip the outer quotes)
for /f "delims=" %%H in ('%VPY% -c "import hashlib; print(hashlib.sha256(open('requirements.txt','rb').read() + open('requirements-api.txt','rb').read()).hexdigest())"') do set "HASH=%%H"
set "OLDHASH="
if exist ".venv\.requirements-hash" set /p OLDHASH=<".venv\.requirements-hash"
if not "%HASH%"=="%OLDHASH%" (
  echo Installing requirements ^(the first time takes a while: it downloads the speech model's libraries^) ...
  "%VPY%" -m pip install --upgrade pip
  "%VPY%" -m pip install -r requirements.txt -r requirements-api.txt
  if errorlevel 1 ( echo Installing the requirements failed - see the messages above. & pause & exit /b 1 )
  > ".venv\.requirements-hash" echo %HASH%
)

rem 4. GPU check (CPU works, but generating speech is very slow without an NVIDIA GPU)
"%VPY%" -c "import torch, sys; sys.exit(0 if torch.cuda.is_available() else 1)" >nul 2>&1
if errorlevel 1 (
  echo.
  echo WARNING: no CUDA ^(NVIDIA^) GPU found. Voice Cloner will run on the CPU, which is VERY slow.
  echo          For a GPU build of PyTorch see https://pytorch.org/get-started/locally/ ^(or use Google Colab, see README^).
  echo.
)

rem 5. Start the API: prints the connect link (with your private pairing key) and opens it in the browser
"%VPY%" -m voice_cloner api --open %*
pause
