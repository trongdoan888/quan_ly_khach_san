@echo off
REM One-time setup for running locally (needs Python 3.10+ and Node 18+). No Docker required.
setlocal
cd /d "%~dp0backend" || goto fail

set VENV=.venv
if exist venv\Scripts\python.exe set VENV=venv
if not exist %VENV%\Scripts\python.exe python -m venv %VENV% || goto fail
set PY=%VENV%\Scripts\python.exe

%PY% -m pip install -r requirements.txt || goto fail
%PY% manage.py migrate || goto fail
REM demo accounts and data, only into an empty database
%PY% manage.py shell -c "import sys; from authentication.models import User; sys.exit(User.objects.exists())" && %PY% seed_data.py

cd /d "%~dp0frontend" || goto fail
call npm install || goto fail

echo.
echo Setup done. Run start.bat, then open http://localhost:3000
pause
exit /b 0

:fail
echo.
echo Setup failed, see the message above.
pause
exit /b 1
