@echo off
REM ClaimVoice one-command start (Windows). Usage: start.bat [--reset] [--no-ai]
setlocal
cd /d "%~dp0"
set PY=
where py >nul 2>nul && set PY=py -3
if "%PY%"=="" where python >nul 2>nul && set PY=python
if "%PY%"=="" ( echo Python 3.10+ is needed: https://www.python.org/downloads/ & exit /b 1 )
%PY% -c "import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)" || ( echo Python 3.10 or newer is needed. & exit /b 1 )
if not exist .venv\Scripts\python.exe ( echo Creating .venv & %PY% -m venv .venv || exit /b 1 )
fc /b requirements.txt .venv\cv_requirements >nul 2>nul || (
  echo Installing packages, first run takes about a minute
  .venv\Scripts\python -m pip install -q -r requirements.txt || ( echo pip install failed & exit /b 1 )
  copy /y requirements.txt .venv\cv_requirements >nul
)
if "%DATA_DIR%"=="" set DATA_DIR=%CD%\data
if "%1"=="--reset" rmdir /s /q "%DATA_DIR%" 2>nul
if not exist "%DATA_DIR%" mkdir "%DATA_DIR%"
set CV_AI_OFF=
if "%1"=="--no-ai" ( set CV_AI_OFF=1 & echo AI assist: off ) else if exist .secrets\gemini_free.key (
  set CV_LLM_PROVIDER=gemini
  set CV_GEMINI_KEY_FILE=%CD%\.secrets\gemini_free.key
  set CV_AI_MIN_INTERVAL=4.5
  echo AI assist: on ^(key file found; key not shown^)
) else ( echo AI assist: off ^(no key in .secrets^). Rules only. )
if "%PORT%"=="" set PORT=3000
echo ClaimVoice: http://localhost:%PORT%   logins dr.rao / sister.lakshmi / swathi / admin, password demo123, PIN 1234. Ctrl+C to stop.
start "" cmd /c "timeout /t 4 >nul & start http://localhost:%PORT%"
.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port %PORT%
