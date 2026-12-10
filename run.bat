@echo off
setlocal
set "SCRIPT_DIR=%~dp0"
set "PYTHONDONTWRITEBYTECODE=1"

if exist "%SCRIPT_DIR%.venv\Scripts\pythonw.exe" (
    start "" "%SCRIPT_DIR%.venv\Scripts\pythonw.exe" -B "%SCRIPT_DIR%imagipanel.pyw" %*
    exit /b 0
)

if exist "%SCRIPT_DIR%.venv\Scripts\python.exe" (
    "%SCRIPT_DIR%.venv\Scripts\python.exe" -B "%SCRIPT_DIR%imagipanel.py" %*
    exit /b %ERRORLEVEL%
)

where pythonw.exe >nul 2>&1
if %ERRORLEVEL%==0 (
    start "" pythonw.exe -B "%SCRIPT_DIR%imagipanel.pyw" %*
    exit /b 0
)

python.exe -B "%SCRIPT_DIR%imagipanel.py" %*
exit /b %ERRORLEVEL%
