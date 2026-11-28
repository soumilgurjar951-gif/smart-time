@echo off
REM Run ODRMS (backend + frontend) together.
REM Requires: Python venv at backend\.venv, Node deps installed (npm install).

setlocal
cd /d %~dp0

echo Starting backend on http://localhost:8001 ...
start "ODRMS Backend" cmd /k "cd /d %~dp0backend && .venv\Scripts\python.exe manage.py runserver 0.0.0.0:8001 --noreload"

echo Starting frontend on http://localhost:5173 ...
start "ODRMS Frontend" cmd /k "cd /d %~dp0 && npm run dev"

echo.
echo Backend:  http://localhost:8001
echo Frontend: http://localhost:5173
echo.
echo Close the two windows to stop.
endlocal