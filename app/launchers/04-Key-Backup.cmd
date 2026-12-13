@echo off
cd /d "%~dp0"
echo Staff-data encryption key backup. Save it OUTSIDE this folder (e.g. USB).
"%~dp0python\python.exe" -X utf8 -B "%~dp0tools\key-export.py"
pause
