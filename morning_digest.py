"""Morning update (08:00 daily): one push summarizing what needs Donald today, from real data. Silent lines omitted."""
import os, sys, json, subprocess, datetime as dt
sys.path.insert(0, os.path.expanduser("~/desk"))
import posting as P
H = os.path.expanduser("~"); d = dt.date.today(); L = []
def prod(code):
    o = subprocess.run(["ssh","-i",f"{H}/.ssh/id_ed25519_agent","-o","BatchMode=yes","-o","ConnectTimeout=10","deploy@prod",f"cd /srv/dsp/current && php artisan tinker --execute='{code}'"],capture_output=True,text=True,timeout=90)
    return o.stdout.strip()
try:
    r = json.loads(prod('echo json_encode(DB::table("inquiries")->where("created_at",">",now()->subHours(24))->get(["primary_name","event_type","event_date","heard_about","status"]));') or "[]")
    for q in r: L.append(f"New inquiry: {q['primary_name']} ({q['event_type']}, {q['event_date']}, heard: {q.get('heard_about') or '?'}), status {q['status']}")
except Exception: L.append("Could not check inquiries (server unreachable).")
with P.db() as c:
    p = c.execute("select to_char(scheduled_at,'HH24:MI'),left(caption,40) from posts where status='approved' and scheduled_at::date=current_date order by scheduled_at").fetchall()
    if p: L.append(f"Posts today: {len(p)} (first {p[0][0]}: {p[0][1]})")
    e = c.execute("select count(*) from emails where status='approved' and (scheduled_at is null or scheduled_at::date<=current_date)").fetchone()[0]
    if e: L.append(f"Outreach emails due to send: {e}")
    dr = c.execute("select count(*) from posts where status='draft'").fetchone()[0]
    if dr: L.append(f"{dr} post drafts waiting for review")
    n = c.execute("select count(*) from notifications where not seen and at > now()-interval '24 hours'").fetchone()[0]
    if n: L.append(f"{n} unread alerts from the last day")
wl = f"{H}/desk/state/watchdog.log"
if os.path.exists(wl):
    last = open(wl).read().strip().splitlines()[-1]
    if " OK" not in last: L.append("Watchdog problem: " + last[20:160])
t = f"{H}/desk/state/current_task.md"
if os.path.exists(t) and os.path.getsize(t) > 0: L.append("Open task: " + open(t).read()[:100].replace("\n", " "))
if not L: L = ["Nothing needs you today. All jobs healthy."]
P.notify("Morning update", " | ".join(L)[:600], key=f"morning-{d}", hours=20)
