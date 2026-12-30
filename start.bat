@echo off
cd /d "%~dp0"
set "TCL_LIBRARY=%~dp0python\Library\lib\tcl8.6"
set "TK_LIBRARY=%~dp0python\Library\lib\tk8.6"
"%~dp0python\python.exe" -E -s launcher.py
if errorlevel 1 pause
