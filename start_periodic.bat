@echo off
cd /d %~dp0backend
title Hotel Periodic Jobs
set PY=venv\Scripts\python.exe
if exist .venv\Scripts\python.exe set PY=.venv\Scripts\python.exe
%PY% manage.py periodic --loop
pause
