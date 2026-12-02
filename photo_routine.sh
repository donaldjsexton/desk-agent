#!/bin/bash
# Headless photo-agent routine. Skips when Donald drives the desktop or a run is active.
[ -e /home/agent/desk/state/human_control ] && exit 0
exec 9>/tmp/photo_routine.lock; flock -n 9 || exit 0
export DISPLAY=:0 HOME=/home/agent PATH=/home/agent/.local/bin:$PATH
cd /home/agent/Desktop
MODE=${1:-weekday}
if [ "$MODE" = weekly ]; then T="Sunday weekly review per ~/Documents/photo-routines-RUNBOOK.md"; else T="Weekday routine steps 1-4 in ~/Documents/photo-routines-RUNBOOK.md"; fi
timeout 2400 claude -p --model claude-sonnet-5-5 --permission-mode auto --append-system-prompt "You are the Photography agent running an unattended scheduled routine for Donald Sexton Photography. Follow the runbook exactly. Donald authorized routine work without approval; never enter passwords, spend money, or change prices. Stop and push only for real problems. Redirect big outputs to ~/desk/state/out/. End by saving a brain note." "$T. Today is $(date +%F). Messages from other agents (a2a inbox photo): $(a2a inbox photo | head -c 3000). Handle them as part of this run." >> /home/agent/desk/state/photo_routine.log 2>&1
