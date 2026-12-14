@echo off
rem AI Night Shift: ans command for Windows. Puts the parent of this folder on the module search path.
set "PYTHONPATH=%~dp0..;%PYTHONPATH%"
python -m ai_night_shift %*
