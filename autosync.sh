#!/bin/bash
# Commit and push any changes in ~/desk (state/, backups, venv are gitignored)
cd ~/desk || exit 1
git add -A
git diff --cached --quiet && exit 0
git commit -q -m "Auto-sync $(date '+%Y-%m-%d %H:%M')"
git push -q origin main
