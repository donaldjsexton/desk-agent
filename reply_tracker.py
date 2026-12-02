#!/usr/bin/env python3
"""Check Gmail for replies/bounces from CRM contacts who were emailed (outreach_log). Logs outcome, pushes a flag.
Never sends and never sets dnc automatically: replies are flagged for Donald to read."""
import json, re, subprocess, sys, urllib.parse
sys.path.insert(0, "/home/agent/desk")
import posting

ACCT = "donald@donaldsextonphotography.com"
def api(u):
    r = subprocess.run(["google-agent", "api", ACCT, u], capture_output=True, text=True)
    return json.loads(r.stdout) if r.stdout.strip() else {}

def search(q):
    return api("https://gmail.googleapis.com/gmail/v1/users/me/messages?maxResults=10&q=" + urllib.parse.quote(q)).get("messages", [])

def snippet(mid):
    d = api(f"https://gmail.googleapis.com/gmail/v1/users/me/messages/{mid}?format=metadata&metadataHeaders=Subject")
    return d.get("snippet", "")[:160]

NO = re.compile(r"\b(unsubscribe|stop (emailing|writing)|do not (contact|email)|remove me|not interested|no thanks)\b", re.I)
found = []
with posting.db() as c:
    rows = c.execute("""select o.id,o.client_id,cl.name,cl.email,o.sent_at from outreach_log o join clients cl on cl.id=o.client_id
        where o.outcome is null and cl.email is not null""").fetchall()
    for oid, cid, name, email, sent in rows:
        d = sent.strftime("%Y/%m/%d")
        bounce = search(f"from:mailer-daemon after:{d} \"{email}\"")
        if bounce:
            c.execute("update outreach_log set outcome='bounced',outcome_at=current_date,note=%s where id=%s", ("bounce seen", oid))
            c.execute("update clients set notes=coalesce(notes,'')||' | EMAIL BOUNCED' where id=%s and coalesce(notes,'') not like '%%EMAIL BOUNCED%%'", (cid,))
            found.append(f"BOUNCE {name}")
            continue
        msgs = search(f"from:{email} after:{d}")
        if msgs:
            s = snippet(msgs[0]["id"])
            out = "dnc_request" if NO.search(s) else "replied"
            c.execute("update outreach_log set outcome=%s,outcome_at=current_date,note=%s where id=%s", (out, s, oid))
            found.append(f"{'STOP?' if out=='dnc_request' else 'REPLY'} {name}: {s[:80]}")
if found:
    print("\n".join(found))
    posting.notify("CRM: replies to review", "; ".join(found)[:180], key="replies" + str(len(found)) + found[0][:30], hours=6)
else:
    print("no new replies")
