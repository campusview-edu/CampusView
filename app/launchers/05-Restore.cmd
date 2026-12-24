@echo off
cd /d "%~dp0"
"%~dp0python\python.exe" -X utf8 -B "%~dp0tools\restore.py"
pause
