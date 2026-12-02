"""Nightly daily note (23:30): ~/memory/YYYY-MM-DD.md. No LLM; pulls what actually happened today. Append 'Held back' lines via brain note tagged held-back."""
import os, sys, datetime as dt
sys.path.insert(0, os.path.expanduser("~/desk"))
import posting as P
H = os.path.expanduser("~"); d = dt.date.today(); L = [f"# {d} ({d.strftime('%A')})"]
with P.db() as c:
    def sec(t, q, fmt):
        rows = c.execute(q).fetchall(); L.append(f"\n## {t}")
        L.extend([fmt(r) for r in rows] or ["- none"])
    sec("Posts", "select status,left(caption,60),scheduled_at from posts where decided_at::date=current_date or (status='published' and scheduled_at::date=current_date) order by scheduled_at", lambda r: f"- {r[0]}: {r[1]}")
    sec("Emails", "select status,coalesce(to_name,to_email),step,coalesce(note,'') from emails where decided_at::date=current_date or created_at::date=current_date", lambda r: f"- {r[0]} {r[1]} ({r[2]}) {r[3]}")
    sec("Outreach logged", "select cl.name,o.step,o.outcome from outreach_log o join clients cl on cl.id=o.client_id where o.sent_at=current_date", lambda r: f"- {r[0]}: {r[1]} {r[2] or ''}")
    sec("Alerts sent to Donald", "select to_char(at,'HH24:MI'),title,left(body,100) from notifications where at::date=current_date order by at", lambda r: f"- {r[0]} {r[1]}: {r[2]}")
    sec("Memory notes saved today", "select kind,title from memories where created_at::date=current_date and deleted_at is null order by id", lambda r: f"- {r[0]}: {r[1]}")
    sec("Held back / skipped (and why)", "select title,left(body,160) from memories where created_at::date=current_date and deleted_at is null and 'held-back'=any(tags)", lambda r: f"- {r[0]}: {r[1]}")
wl = f"{H}/desk/state/watchdog.log"
if os.path.exists(wl): L += ["\n## Watchdog (last)", "- " + open(wl).read().strip().splitlines()[-1][:200]]
os.makedirs(f"{H}/memory", exist_ok=True)
open(f"{H}/memory/{d}.md", "w").write("\n".join(L) + "\n")
