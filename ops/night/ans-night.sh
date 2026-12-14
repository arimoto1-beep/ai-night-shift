#!/bin/sh
# AI Night Shift: periodic-start wrapper for Linux (TEMPLATE). See README.md in this folder (Japanese).
# This file only starts one safe "tick". It does NOT register anything, and it never clears HALT or STOP.
# Edit the values below, then let YOUR scheduler (cron / systemd timer / ...) call this file. chmod +x is needed.
ANS_HOME="/path/to/ai-night-shift"
ANS_LOG="${HOME}/ans-night.log"
UNTIL="06:30"
# Do not export API keys here. The tool refuses to start on a non-subscription login.
cd "$ANS_HOME" || exit 2
echo "[$(date '+%F %T')] night tick" >> "$ANS_LOG"
PYTHONPATH="$ANS_HOME${PYTHONPATH:+:$PYTHONPATH}" python3 -m ai_night_shift night --profile haiku --until "$UNTIL" >> "$ANS_LOG" 2>&1
exit $?
