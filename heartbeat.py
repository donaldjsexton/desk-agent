"""Hourly heartbeat. Silent when healthy; pushes (once/day per problem, via posting.notify) only on real problems.
Appends one line per run to state/heartbeat.log. Weekly review notes go to state/out/weekly-YYYY-WW.txt (not pushed)."""
import datetime as dt, json, subprocess, os, requests
import posting as P

problems = []
now = dt.datetime.now(P.TZ)


def chk(name, ok, msg):
    if not ok:
        problems.append((name, msg))


# 1 publisher alive
r = subprocess.run(["systemctl", "is-active", "desk-publisher"], capture_output=True, text=True).stdout.strip()
chk("publisher", r == "active", f"desk-publisher is {r}")

# 2 site up
try:
    chk("site", requests.get(P.SITE, timeout=20).status_code == 200, "Website did not return 200")
except Exception as e:
    chk("site", False, f"Website unreachable: {str(e)[:60]}")

# 3 queue coverage: tomorrow must have an approved/draft post; unapproved posts due soon are handled by posting.py
with P.db() as c:
    tom = (now + dt.timedelta(days=1)).date()
    n = c.execute("select count(*) from posts where status in ('draft','approved') and (scheduled_at at time zone 'America/New_York')::date=%s", (tom,)).fetchone()[0]
    chk("queue", n > 0, "Nothing queued for tomorrow's post. Hand over a gallery or approve a draft.")
    failed = c.execute("select count(*) from posts where status='failed' and decided_at > now() - interval '3 days'").fetchone()[0]
    chk("failed", failed == 0, f"{failed} post(s) failed recently. Check the Posts tab.")


# 3b queue runway: warn when fewer than 3 days are covered
with P.db() as c:
    ahead = c.execute("select count(distinct (scheduled_at at time zone 'America/New_York')::date) from posts where status in ('draft','approved') and scheduled_at > now() and scheduled_at < now() + interval '3 days'").fetchone()[0]
    chk("runway", ahead >= 2, f"Only {ahead} day(s) of the next 3 have a post queued. Hand over a gallery.")

# 3b2 early warning for Photo: thin posts (few photos) and low stock
with P.db() as c:
    thin = c.execute("select count(*) from posts where status in ('draft','approved') and scheduled_at > now() and kind <> 'reel' and not exists (select 1 from unnest(images) i where i like '%-ad-%') and coalesce(array_length(images,1),0) < 8").fetchone()[0]
    chk("thinposts", thin == 0, f"{thin} queued post(s) have fewer than 8 photos. Photo agent: upgrade them.")
    stock = c.execute("select count(*) from posts where status in ('draft','approved') and scheduled_at > now()").fetchone()[0]
    chk("lowstock", stock >= 4, f"Only {stock} future post(s) queued. Photo agent: line up more before the queue runs dry.")

# 3c key pages stay up
for path in ("/family-portraits", "/sitemap.xml"):
    try:
        chk("page" + path, requests.get(P.SITE + path, timeout=20, headers={"User-Agent": "curl/8"}).status_code == 200, f"{path} is not returning 200")
    except Exception as e:
        chk("page" + path, False, f"{path} unreachable: {str(e)[:50]}")

# 3d new inquiries nobody has answered (one push per inquiry; spam-looking ones are flagged as such)
try:
    rt = (P.HOME / ".config/dsp-mcp/token.read").read_text().strip()
    j = requests.post(P.SITE + "/mcp/cms", timeout=30, headers={"Authorization": f"Bearer {rt}", "Accept": "application/json, text/event-stream", "User-Agent": "curl/8"},
                      json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "list_inquiries", "arguments": {}}})
    inqs = json.loads(j.json()["result"]["content"][0]["text"])["inquiries"]
    for q in inqs:
        if q.get("status") != "new" or q.get("first_responded_at"):
            continue
        age = now - dt.datetime.fromisoformat(q["created_at"])
        if age > dt.timedelta(days=3) or age < dt.timedelta(minutes=30):
            continue
        blob = " ".join(str(v) for v in q.values() if isinstance(v, str)).lower()
        spam = any(w in blob for w in ("seo", "website", "worth a few minutes", "built a", "backlink", "web design", "marketing agency", "guest post", "ranking"))
        if spam:  # Donald 2026-11-24: screen before notifying; spam gets no push (kept in the log)
            print(f"inquiry {q['id']} {q.get('primary_name')} looks like spam; no notification", flush=True)
            continue
        maybe = ""
        try:  # embedding triage: only labels, never suppresses the push
            import sys as _s; _s.path.insert(0, "/home/agent/desk"); import embedtools as _E
            if _E.spam_margin(blob) > 0.05: maybe = " Possibly spam."
        except Exception:
            pass
        P.notify("Desk heartbeat", f"New inquiry: {q.get('primary_name')} ({q.get('event_type')}, {q.get('event_date')}). Not answered yet.{maybe}", key=f"inq-{q['id']}", hours=72)
except Exception as e:
    chk("inquiries", False, f"Inquiry check failed: {str(e)[:60]}")

# 4 MCP token + Meta token reachable
try:
    tok = (P.HOME / ".config/dsp-mcp/token").read_text().strip()
    j = requests.post(P.SITE + "/mcp/cms", timeout=30, headers={"Authorization": f"Bearer {tok}", "Accept": "application/json, text/event-stream", "User-Agent": "curl/8"},
                      json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    chk("mcp", j.status_code == 200, f"Site MCP returned {j.status_code}")
except Exception as e:
    chk("mcp", False, f"Site MCP check failed: {str(e)[:60]}")
try:
    m = json.loads((P.STATE / "secrets/meta.json").read_text())
    j = requests.get(f"{P.GRAPH}/{m['page_id']}", params={"fields": "name", "access_token": m.get("page_token") or m.get("token", "")}, timeout=30)
    chk("meta", j.status_code == 200, "Facebook Page token rejected; needs a new token.")
except Exception as e:
    chk("meta", False, f"Facebook check failed: {str(e)[:60]}")

# 4b photo pool runway: each day uses one gallery
try:
    with P.db() as c:
        n = c.execute("select count(*) from post_pool where state='new'").fetchone()[0]
    chk("pool", n >= 14, f"Only {n} unused galleries left in the post pool (about {n} days). Re-run ptpool.py on fresh galleries.")
except Exception as e:
    chk("pool", False, f"Pool check failed: {str(e)[:60]}")

# 4c approved posts stuck past their time (publisher not publishing)
try:
    with P.db() as c:
        n = c.execute("select count(*) from posts where status='approved' and scheduled_at < now() - interval '90 minutes'").fetchone()[0]
    chk("stuck", n == 0, f"{n} approved post(s) are more than 90 minutes overdue.")
except Exception as e:
    chk("stuck", False, f"Stuck-post check failed: {str(e)[:60]}")

# 5 disk
st = os.statvfs("/")
chk("disk", st.f_bavail / st.f_blocks > 0.10, "Disk is over 90% full.")

# 6 dated reminders
if now.date() == dt.date(2026, 11, 22):
    problems.append(("googleone", "Reminder: Google One payment due 11-23."))

for name, msg in problems:
    P.notify("Desk heartbeat", msg, key="hb-" + name)

# weekly review file (Sundays), plain stats, no push
if now.weekday() == 6 and now.hour == 18:
    with P.db() as c:
        rows = c.execute("select status,count(*) from posts where created_at > now() - interval '7 days' group by 1").fetchall()
        pool = c.execute("select count(*) from post_pool where coalesce(state,'')<>'onsite'").fetchone()[0] if False else None
    (P.STATE / "out").mkdir(exist_ok=True)
    (P.STATE / "out" / f"weekly-{now.strftime('%Y-%W')}.txt").write_text(f"{now:%F} posts last 7d: {rows}\nproblems now: {problems}\n")

with open(P.STATE / "heartbeat.log", "a") as f:
    f.write(f"{now:%F %T} {'OK' if not problems else 'PROBLEMS: ' + '; '.join(n for n, _ in problems)}\n")
