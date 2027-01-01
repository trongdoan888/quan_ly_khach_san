@echo off
REM Opens backend, frontend and periodic jobs in their own windows. Run setup.bat once first.
start "" "%~dp0start_backend.bat"
start "" "%~dp0start_frontend.bat"
start "" "%~dp0start_periodic.bat"
