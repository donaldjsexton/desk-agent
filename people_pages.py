"""One markdown page per client (regenerated nightly) in ~/desk/people/. From CRM clients + outreach_log + emails. Lookup: grep -ril 'name' ~/desk/people."""
import os, sys, re
sys.path.insert(0, os.path.expanduser("~/desk"))
import posting as P
D = os.path.expanduser("~/desk/people"); os.makedirs(D, exist_ok=True); n = 0
with P.db() as c:
    rows = c.execute("""select id,name,email,shoot_type,first_contact,last_contact,msg_count,state,dnc,dnc_reason,notes from clients
        where exists(select 1 from outreach_log o where o.client_id=clients.id) or exists(select 1 from emails e where e.client_id=clients.id) or state is not null or notes is not null""").fetchall()
    for cid, name, email, st, fc, lc, mc, state, dnc, dr, notes in rows:
        L = [f"# {name or email}", f"- Email: {email}", f"- Type: {st or '?'}; state: {state or '?'}; first contact {fc}, last {lc}, {mc or 0} messages"]
        if dnc: L.append(f"- DO NOT CONTACT: {dr}")
        if notes: L.append(f"- Notes: {notes}")
        for r in c.execute("select sent_at,step,coalesce(outcome,'no reply logged'),coalesce(note,'') from outreach_log where client_id=%s order by sent_at", (cid,)):
            L.append(f"- Outreach {r[0]}: {r[1]} -> {r[2]} {r[3]}")
        for r in c.execute("select status,step,left(subject,60) from emails where client_id=%s order by id", (cid,)):
            L.append(f"- Email {r[0]}: {r[1]} \"{r[2]}\"")
        slug = re.sub(r"[^a-z0-9]+", "-", (name or email or str(cid)).lower()).strip("-")[:50] + f"-{cid}"
        open(f"{D}/{slug}.md", "w").write("\n".join(L) + "\n"); n += 1
print(n, "pages")
