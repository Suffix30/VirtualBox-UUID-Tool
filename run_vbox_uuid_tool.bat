@echo off
cd /d "%~dp0"
py -3 -c "import sv_ttk" 2>nul || py -3 -m pip install --user --quiet sv-ttk
py -3 vbox_uuid_tool.py
if errorlevel 1 echo Failed to start VirtualBox UUID Tool.
pause
