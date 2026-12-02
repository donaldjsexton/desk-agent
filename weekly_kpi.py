"""Weekly KPI report (Sundays 19:00). Writes state/out/kpi-YYYY-WW.md, one push. Real data only."""
import os, sys, json, subprocess, datetime as dt
sys.path.insert(0, os.path.expanduser("~/desk"))
import posting as P
H = os.path.expanduser("~"); now = dt.date.today(); L = [f"# KPI week ending {now}"]
def prod(code):
    o = subprocess.run(["ssh","-i",f"{H}/.ssh/id_ed25519_agent","-o","BatchMode=yes","deploy@prod",f"cd /srv/dsp/current && php artisan tinker --execute='{code}'"],capture_output=True,text=True,timeout=90)
    return o.stdout.strip()
try:
    r = json.loads(prod('echo json_encode(DB::table("inquiries")->where("created_at",">",now()->subDays(7))->get(["event_type","heard_about","utm_source","status"]));'))
    prev = json.loads(prod('echo DB::table("inquiries")->whereBetween("created_at",[now()->subDays(14),now()->subDays(7)])->count();') or "0")
    L.append(f"## Inquiries: {len(r)} this week (prior week {prev})")
    for k in ("heard_about","utm_source","event_type"):
        c = {}
        for x in r: c[x.get(k) or "(none)"] = c.get(x.get(k) or "(none)",0)+1
        L.append(f"- by {k}: " + ", ".join(f"{a} {b}" for a,b in sorted(c.items(), key=lambda t:-t[1])))
except Exception as e: L.append(f"## Inquiries: unavailable ({str(e)[:60]})")
try:
    with P.db() as c:
        o = c.execute("select coalesce(outcome,'no reply yet'),count(*) from outreach_log where sent_at > current_date-7 group by 1").fetchall()
        L.append("## Outreach sent last 7 days: " + (", ".join(f"{a} {b}" for a,b in o) or "none"))
        p = c.execute("select status,count(*) from posts where created_at > now()-interval '7 days' group by 1").fetchall()
        L.append("## Posts created last 7 days: " + (", ".join(f"{a} {b}" for a,b in p) or "none"))
except Exception as e: L.append(f"## DB stats unavailable ({str(e)[:60]})")
g = f"{H}/Documents/gsc-weekly-latest.md"
if os.path.exists(g): L += ["## Search Console (latest)"] + open(g).read().splitlines()[:12]
out = f"{H}/desk/state/out/kpi-{now.strftime('%G-%V')}.md"; open(out,"w").write("\n".join(L)+"\n")
P.notify("Weekly KPI", L[1][3:] + f". Full: {out}", key="kpi-"+now.strftime('%G-%V'), hours=160)
