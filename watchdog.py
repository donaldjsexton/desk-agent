"""Job watchdog (hourly via cron). Silent when healthy; pushes via posting.notify once/day per problem.
Checks: backup pull result+freshness, newest backup zip, biweekly review log, caption job, maint/autosync freshness, prod cron freshness."""
import os, glob, time, subprocess, datetime as dt, sys
sys.path.insert(0, os.path.expanduser("~/desk"))
import posting as P
H = os.path.expanduser("~"); now = time.time(); problems = []
def age_h(p): return (now - os.path.getmtime(p)) / 3600 if os.path.exists(p) else 1e9
def bad(k, m): problems.append((k, m))

# backup pull
pl = f"{H}/backups/dsp/pull.log"
if age_h(pl) > 26: bad("pull-stale", "Backup copy to this machine hasn't run in over 26 hours.")
else:
    last = open(pl).read().strip().splitlines()[-1]
    if "FAILED" in last: bad("pull-failed", "Last backup copy failed: " + last[-60:])
zips = glob.glob(f"{H}/backups/dsp/zips/*.zip")
if not zips or min(age_h(z) for z in zips) > 36: bad("zip-old", "Newest server backup zip is over 36 hours old (server backup may not be running).")

# freshness of local cron jobs
for path, hrs, name in [(f"{H}/desk/state/heartbeat.log", 3, "Heartbeat")]:
    if age_h(path) > hrs: bad("stale-" + name, f"{name} hasn't logged in over {hrs} hours.")

# biweekly review errors
bl = f"{H}/desk/state/biweekly_review.log"
if os.path.exists(bl) and os.path.getmtime(bl) > os.path.getmtime(f"{H}/desk/biweekly_review.sh") and "failed to run" in open(bl).read()[-600:]:
    bad("biweekly", "Biweekly strategy review failed to run.")

# caption job
cl = f"{H}/desk/alt/run.log"
if os.path.exists(cl) and age_h(cl) < 30 and os.path.getsize(cl) > 0:
    bad("caption", "Caption job logged errors: " + open(cl).read()[-80:].replace("\n", " "))

# prod crons (one ssh): newest backup file on prod < 36h
try:
    o = subprocess.run(["ssh", "-i", f"{H}/.ssh/id_ed25519_agent", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "deploy@prod",
        "find '/srv/dsp/shared/backups/Donald Sexton Photography' -type f -mmin -2160 | head -1"], capture_output=True, text=True, timeout=30)
    if o.returncode == 0 and not o.stdout.strip(): bad("prod-backup", "No new backup on the server in 36 hours.")
    elif o.returncode != 0: bad("prod-ssh", "Can't reach the server over SSH.")
except Exception as e: bad("prod-ssh", "Server check failed: " + str(e)[:50])

with open(f"{H}/desk/state/watchdog.log", "a") as f:
    f.write(f"{dt.datetime.now().isoformat(timespec='seconds')} {'OK' if not problems else problems}\n")
for k, m in problems: P.notify("Watchdog", m, key="wd-" + k)
