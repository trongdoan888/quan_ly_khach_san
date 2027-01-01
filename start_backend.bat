@echo off
cd /d "%~dp0backend"
title Hotel Backend
set PY=venv\Scripts\python.exe
if exist .venv\Scripts\python.exe set PY=.venv\Scripts\python.exe
%PY% manage.py migrate
%PY% manage.py runserver 127.0.0.1:8000
pause
