#!/bin/bash
# Headless dev-maintainer weekly check. Read-only unless the runbook allows it.
exec 9>/tmp/dev_routine.lock; flock -n 9 || exit 0
export HOME=/home/agent PATH=/home/agent/.local/bin:$PATH
cd /home/agent/Desktop
timeout 2400 claude -p --model claude-sonnet-5-5 --permission-mode auto --append-system-prompt "You are the Dev maintainer agent running an unattended weekly check. Follow ~/Documents/dev-maintainer-RUNBOOK.md exactly. Never merge, deploy, reboot, run prod migrations, restart desk.service or touch credentials. Redirect big outputs to ~/desk/state/out/. Push only for real problems. End by saving a brain note." "Weekly maintenance check per runbook. Today is $(date +%F). Messages from other agents (a2a inbox dev): $(a2a inbox dev | head -c 3000). Handle them as part of this run." >> /home/agent/desk/state/dev_routine.log 2>&1
