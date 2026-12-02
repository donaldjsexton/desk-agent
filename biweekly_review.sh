#!/bin/bash
# Every-2-weeks strategy review (cron runs Sundays 09:00; only even ISO weeks proceed). Read-only.
[ $((10#$(date +%V) % 2)) -eq 0 ] || [ "$1" = "--force" ] || exit 0
exec 9>/tmp/biweekly_review.lock; flock -n 9 || exit 0
export HOME=/home/agent PATH=/home/agent/.local/bin:/usr/local/bin:/usr/bin:/bin
cd /home/agent/Desktop
D=$(date +%F)
timeout 2400 claude -p --model claude-sonnet-5-5 --permission-mode auto --append-system-prompt "You are running Donald Sexton's unattended biweekly strategy review. READ-ONLY: never send, post, spend, enter credentials, no Chrome/xdotool. Redirect big outputs to ~/desk/state/out/." "Do a full strategy review as of $D, modeled on ~/desk/state/out/strategy_review.md (last one 2026-11-29: read it first and compare). Use real data only: brain recall, GSC weekly (~/Documents/gsc-weekly-latest.md), GA4, Facebook insights, postq list, outreach_log and clients tables (minis outreach results, replies), inquiries, reviews, Meta ads status. Sections: what changed since last review (numbers vs previous), what's working, what's not, the pivot (3-5 prioritized moves, each marked with what needs Donald), what to stop, data gaps. Write ~/desk/state/out/strategy_review_$D.md, save a brain note (kind project, tag strategy,review), then run: a2a send --from main main 'Biweekly review ready :: ~/desk/state/out/strategy_review_$D.md, summary in brain' " >> /home/agent/desk/state/biweekly_review.log 2>&1
