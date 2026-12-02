#!/home/agent/desk/venv/bin/python
"""Export brain clients to JSON for `php artisan crm:import-brain <file>`. Usage: export_brain_crm.py out.json"""
import json, sys, psycopg
out = sys.argv[1]
with psycopg.connect("dbname=brain") as c:
    cur = c.execute("select email,name,shoot_type,first_contact,last_contact,dnc,dnc_reason,sources,notes from clients order by id")
    cols = [d.name for d in cur.description]
    rows = [{k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in zip(cols, r)} for r in cur.fetchall()]
json.dump({"clients": rows}, open(out, "w"), indent=1)
print(len(rows), "clients ->", out)
