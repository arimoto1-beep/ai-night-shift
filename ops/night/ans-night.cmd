@echo off
rem AI Night Shift: periodic-start wrapper for Windows (TEMPLATE). See README.md in this folder (Japanese).
rem This file only starts one safe "tick". It does NOT register anything, and it never clears HALT or STOP.
rem Edit the values below, then let YOUR scheduler call this file. The core does not depend on the scheduler.
set "ANS_HOME=C:\path\to\ai-night-shift"
set "ANS_LOG=%USERPROFILE%\ans-night.log"
set "UNTIL=06:30"
rem Do not put API keys here. The tool refuses to start on a non-subscription login.
set "PYTHONPATH=%ANS_HOME%;%PYTHONPATH%"
cd /d "%ANS_HOME%" || exit /b 2
echo [%DATE% %TIME%] night tick >> "%ANS_LOG%"
python -m ai_night_shift night --profile haiku --until %UNTIL% >> "%ANS_LOG%" 2>&1
exit /b %ERRORLEVEL%
