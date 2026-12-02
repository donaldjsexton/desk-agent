#!/bin/bash
# Local maintenance: claude.json guard, state/out sweep, routine-log check. Safe to run repeatedly (hourly via cron).
OUT=/home/agent/desk/state/out
alert(){ /home/agent/desk/venv/bin/python -c "import sys;sys.path.insert(0,'/home/agent/desk');import posting as P;P.notify('Desk maint',sys.argv[1],key=sys.argv[2],hours=24)" "$1" "$2"; }

# 1. ~/.claude.json must parse; else restore newest backup
if ! python3 -c "import json;json.load(open('/home/agent/.claude.json'))" 2>/dev/null; then
  b=$(ls -t /home/agent/.claude/backups/.claude.json.backup.* 2>/dev/null | head -1)
  if [ -n "$b" ] && python3 -c "import json,sys;json.load(open(sys.argv[1]))" "$b"; then
    cp /home/agent/.claude.json /home/agent/.claude.json.corrupt.$(date +%s); cp "$b" /home/agent/.claude.json
    alert "claude.json was invalid; restored from $b" maint-claudejson
  else alert "claude.json invalid and no good backup found" maint-claudejson; fi
fi

# 2. sweep old output files (30 days), keep repos/ and anything not a plain file
find "$OUT" -maxdepth 1 -type f -mtime +30 ! -name autosync.log ! -name "*notes*.md" -delete

# 3. routine logs: alert on auth / limit errors in the last 2h
for f in /home/agent/desk/state/*routine*.log /home/agent/desk/state/dev_routine.log; do
  [ -f "$f" ] || continue
  if [ -n "$(find "$f" -mmin -120)" ] && tail -n 40 "$f" | grep -qiE "please run /login|invalid api key|authentication_error|usage limit reached|credit balance is too low|OAuth token has expired"; then
    alert "$(basename "$f") shows an auth/limit error" "maint-$(basename "$f")"
  fi
done
