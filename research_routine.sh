#!/bin/bash
# Headless research-agent routine. Read-only mandate. Skips when a run is active.
exec 9>/tmp/research_routine.lock; flock -n 9 || exit 0
export HOME=/home/agent PATH=/home/agent/.local/bin:$PATH
cd /home/agent/Desktop
timeout 2400 claude -p --model claude-sonnet-5-5 --permission-mode auto --append-system-prompt "You are the Research agent running an unattended scheduled routine for Donald Sexton. READ-ONLY mandate: never send, post, spend, enter credentials, or edit other agents' files. No Chrome, no xdotool. Follow ~/Documents/research-RUNBOOK.md exactly. Redirect big outputs to ~/desk/state/out/research/. End by saving a brain note." "Daily brief per the runbook. Today is $(date +%F). a2a inbox research: $(a2a inbox research | head -c 3000). Handle these as part of this run." >> /home/agent/desk/state/research_routine.log 2>&1
