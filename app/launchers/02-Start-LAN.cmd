@echo off
setlocal
cd /d "%~dp0"
echo Campus CCTV - http://localhost:8766/
echo Keep this window open. Press Ctrl+C to stop.
echo Open the address above in Edge or Chrome.
"%~dp0python\python.exe" -X utf8 -B "%~dp0server\server.py" --host 0.0.0.0 --port 8766
rem 75: the server closed itself to update; it opens a new window
if "%errorlevel%"=="75" exit /b
pause
