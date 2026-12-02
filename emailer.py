"""Past-client email automation (Donald 2026-11-25: full automation, batches pre-approved via the Desk Emails tab).
Called from posting.tick(): fill(c) keeps the next weekdays' batches queued, approve(c) auto-approves ones due within 20h,
send_due(c) sends approved ones through the Gmail API (google-agent), no browser. Held ones (note contains HOLD) never auto-approve."""
import base64, json, os, subprocess, datetime as dt
from email.mime.text import MIMEText
from zoneinfo import ZoneInfo

TZ = ZoneInfo("America/New_York")
ACCT = "donald@donaldsextonphotography.com"
BATCH = 5
SEND_HOUR = 10
BODY = """Hi {n},

It's Donald from Sexton Photography. I'm booking 20-minute sunset mini sessions for couples and families: 8 edited photos, $200, at a beautiful Clearwater-area spot. Limited spots.

Want one? Just reply and we'll find a date and time that works for you.

If you'd rather not hear from me about this, just say so and I won't write again.

Donald
Donald Sexton Photography, Clearwater, FL"""
SUBJ = "Sunset mini sessions"
BAD_DOMAINS = ("gmx.de", "paypal.com", "invoiceflow", "phishing")


def gapi(url, method="GET", data=None):
    cmd = [os.path.expanduser("~/.local/bin/google-agent"), "api", ACCT, url]
    if method != "GET":
        cmd += ["-X", method, "-d", json.dumps(data)]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
    if r.returncode:
        raise RuntimeError(r.stderr[-200:] or r.stdout[-200:])
    return json.loads(r.stdout)


def _lev1(a, b):
    a, b = a.lower(), b.lower()
    if a == b:
        return True
    if abs(len(a) - len(b)) > 1:
        return False
    i = 0
    while i < min(len(a), len(b)) and a[i] == b[i]:
        i += 1
    return a[i + 1:] == b[i:] or a[i:] == b[i + 1:] or a[i + 1:] == b[i + 1:]


def _name_ok(crm_name, gname):
    """Loose match: equal, typo, prefix/nickname (Jay/Jason), or Gmail name equals any CRM name word."""
    g = gname.lower().strip(".,")
    toks = [t.lower().strip(".,") for t in (crm_name or "").split() if t]
    for t in toks:
        if t == g or _lev1(t, g) or (min(len(t), len(g)) >= 2 and (t.startswith(g) or g.startswith(t))):
            return True
    return False


def profile(addr):
    """Gmail history: (gmail first name or None, shoot type word, message count)."""
    q = f'"{addr}"'
    j = gapi("https://gmail.googleapis.com/gmail/v1/users/me/messages?maxResults=20&q=" + q.replace('"', "%22").replace("@", "%40"))
    ids = [m["id"] for m in j.get("messages", [])]
    name, wed = None, False
    for mid in ids[:12]:
        m = gapi(f"https://gmail.googleapis.com/gmail/v1/users/me/messages/{mid}?format=metadata&metadataHeaders=From&metadataHeaders=To&metadataHeaders=Subject")
        h = {x["name"]: x["value"] for x in m["payload"]["headers"]}
        if "wedding" in h.get("Subject", "").lower():
            wed = True
        for hdr in ("From", "To"):
            for part in h.get(hdr, "").split(","):
                if addr.lower() in part.lower() and "<" in part and not name:
                    name = part.split("<")[0].strip().strip('"').split(" ")[0] or None
    return name, ("wedding" if wed else "session"), len(ids)


def fill_day0(c):
    today = dt.datetime.now(TZ).date()
    day, made = today, 0
    for _ in range(40):
        day += dt.timedelta(days=1)
        if day.weekday() >= 5:
            continue
        if (day - today).days > 32 or made >= 25:
            break
        at = dt.datetime.combine(day, dt.time(SEND_HOUR), TZ)
        if c.execute("select 1 from emails where scheduled_at=%s and step='day0_portraits' limit 1", (at,)).fetchone():
            continue
        rows = c.execute("""select id,name,email from clients c where not dnc and notes like 'confirmed client%%'
            and not exists(select 1 from outreach_log o where o.client_id=c.id and o.step='day0_portraits')
            and not exists(select 1 from emails e where e.client_id=c.id and e.step='day0_portraits' and (e.status in ('draft','approved','sent') or (e.status='skipped' and coalesce(e.note,'') not like '%%auto-skipped%%')))
            and email is not null order by last_contact desc nulls last, id limit 40""").fetchall()
        if not rows:
            return made
        good = 0; holds = 0
        for cid, name, email in rows:
            if good >= BATCH:
                break
            hold = ""
            crm_first = (name or "").split(" ")[0]
            gname, t, n = None, "session", 0
            if any(d in email.lower() for d in BAD_DOMAINS):
                hold = "HOLD: suspicious/unsupported domain"
            else:
                try:
                    gname, t, n = profile(email)
                except Exception as e:
                    hold = f"HOLD: gmail check failed {str(e)[:60]}"
            if not hold:
                if n == 0:
                    hold = "HOLD: no Gmail history"
                elif not crm_first or (gname and not _name_ok(name, gname)):
                    hold = f"HOLD: name mismatch (CRM '{name}', Gmail '{gname}')"
            if hold:
                holds += 1
                if holds > 3:
                    continue
            first = gname or crm_first or "there"
            c.execute("insert into emails(client_id,to_email,to_name,subject,body,scheduled_at,note) values (%s,%s,%s,%s,%s,%s,%s)",
                      (cid, email, name, SUBJ, BODY.format(n=first, t=t), None if hold else at, hold or None))
            if not hold:
                good += 1
        made += 1
    return made

FU_SUBJ = "Re: Portraits this holiday season?"
FU_BODY = """Hi {n},

Quick follow-up in case my last note got buried. I still have a few portrait dates open before the holidays, and sessions fill up fast in December.

If you'd like one, reply with a day or two that could work. If not, no worries at all, and just tell me if you'd rather I not write again.
{ps}
Donald
Donald Sexton Photography, Clearwater, FL"""


FU_MINI_BODY = """Hi {n},

Quick follow-up in case my note about the sunset mini sessions got buried. I still have a few spots: 20 minutes, 8 edited photos, $200.

If you'd like one, reply and we'll find a day and time that works. If not, no worries at all, and just tell me if you'd rather I not write again.

Donald
Donald Sexton Photography, Clearwater, FL"""


def fill_followups(c):
    """Day-10 follow-up (Donald 2026-11-25 full automation): up to BATCH per weekday at SEND_HOUR, for day0 recipients
    10+ days ago who have not replied. The 15% print PS only when the send date is Dec 2-7."""
    today = dt.datetime.now(TZ).date()
    day = today
    for _ in range(40):
        day += dt.timedelta(days=1)
        if day.weekday() >= 5 or day < dt.date(2026, 12, 2):
            continue
        if (day - today).days > 4:
            break
        at = dt.datetime.combine(day, dt.time(SEND_HOUR), TZ)
        if c.execute("select 1 from emails where scheduled_at=%s and step='day10_followup' limit 1", (at,)).fetchone():
            continue
        rows = c.execute("""select cl.id,cl.name,cl.email,o.sent_at from outreach_log o join clients cl on cl.id=o.client_id
            where o.step='day0_portraits' and o.sent_at <= %s and not cl.dnc and cl.email is not null
            and not exists(select 1 from outreach_log o2 where o2.client_id=cl.id and o2.step='day10_followup')
            and not exists(select 1 from emails e where e.client_id=cl.id and e.step='day10_followup' and e.status in ('draft','approved','sent'))
            order by o.sent_at, cl.id limit 20""", (day - dt.timedelta(days=10),)).fetchall()
        good = 0
        for cid, name, email, sent_at in rows:
            if good >= BATCH:
                break
            try:
                q = f"from:{email} after:{sent_at.strftime('%Y/%m/%d')}"
                j = gapi("https://gmail.googleapis.com/gmail/v1/users/me/messages?maxResults=1&q=" + q.replace("@", "%40").replace(":", "%3A").replace(" ", "+"))
            except Exception:
                continue
            if j.get("messages"):
                c.execute("update outreach_log set outcome='replied', outcome_at=current_date where client_id=%s and step='day0_portraits'", (cid,))
                continue
            first = (name or "").split(" ")[0] or "there"
            sj = c.execute("select subject from emails where client_id=%s and step='day0_portraits' and status='sent' order by id desc limit 1", (cid,)).fetchone()
            if sj and "mini" in (sj[0] or "").lower():
                c.execute("insert into emails(client_id,to_email,to_name,subject,body,step,scheduled_at) values (%s,%s,%s,%s,%s,'day10_followup',%s)",
                          (cid, email, name, "Re: Sunset mini sessions", FU_MINI_BODY.format(n=first), at))
                good += 1
                continue
            ps = "\nP.S. Prints and albums from your gallery are 15% off through Dec 7.\n" if dt.date(2026, 12, 2) <= day <= dt.date(2026, 12, 7) else ""
            c.execute("insert into emails(client_id,to_email,to_name,subject,body,step,scheduled_at) values (%s,%s,%s,%s,%s,'day10_followup',%s)",
                      (cid, email, name, FU_SUBJ, FU_BODY.format(n=first, ps=ps), at))
            good += 1


def fill(c):
    n = fill_day0(c)
    try:
        fill_followups(c)
    except Exception:
        pass
    return n


def approve(c):
    c.execute("""update emails set status='approved', decided_at=now(), note=coalesce(note,'')||' [auto-approved]'
        where status='draft' and coalesce(note,'') not like '%%HOLD%%' and scheduled_at between now() and now() + interval '20 hours'""")


def send_due(c):
    rows = c.execute("select id,client_id,to_email,subject,body,step from emails where status='approved' and (scheduled_at is null or scheduled_at<=now()) order by scheduled_at,id").fetchall()
    sent_today = c.execute("select count(*) from emails where status='sent' and decided_at::date=current_date").fetchone()[0]
    for eid, cid, to, subj, body, step in rows:
        if sent_today >= 12:
            break
        dnc = c.execute("select dnc from clients where id=%s", (cid,)).fetchone()
        if dnc and dnc[0]:
            c.execute("update emails set status='skipped', note=coalesce(note,'')||' [client is DNC]' where id=%s", (eid,)); continue
        if c.execute("select 1 from outreach_log where client_id=%s and step=%s", (cid, step)).fetchone():
            c.execute("update emails set status='skipped', note=coalesce(note,'')||' [already in outreach_log]' where id=%s", (eid,)); continue
        try:
            m = MIMEText(body, "plain", "utf-8"); m["To"] = to; m["Subject"] = subj
            r = gapi("https://gmail.googleapis.com/gmail/v1/users/me/messages/send", "POST",
                     {"raw": base64.urlsafe_b64encode(m.as_bytes()).decode()})
            if not r.get("id"):
                raise RuntimeError(str(r)[:150])
            c.execute("update emails set status='sent', decided_at=now(), result=%s where id=%s", (r["id"], eid))
            try:  # read-back: confirm the body actually went out (2026-11-29)
                chk = gapi("https://gmail.googleapis.com/gmail/v1/users/me/messages/%s?format=raw" % r["id"])
                import email as _em
                _m = _em.message_from_bytes(base64.urlsafe_b64decode(chk.get("raw", "") + "=="))
                raw = (_m.get_payload(decode=True) or b"").decode("utf8", "ignore") if not _m.is_multipart() else "".join((x.get_payload(decode=True) or b"").decode("utf8", "ignore") for x in _m.walk() if x.get_content_type() == "text/plain")
                if not chk.get("raw") or body.strip()[:25] not in raw:
                    import posting as _P
                    c.execute("update emails set note=coalesce(note,'')||' [READBACK MISMATCH]' where id=%s", (eid,))
                    _P.notify("Email read-back", f"Sent email to {to} may have gone out without its body (id {r['id']}).", key="rb-%s" % eid)
            except Exception:
                pass
            c.execute("insert into outreach_log(client_id,step,sent_at,channel) values (%s,%s,current_date,'gmail-api')", (cid, step))
            sent_today += 1
        except Exception as e:
            c.execute("update emails set status='failed', result=%s where id=%s", (str(e)[:300], eid))
