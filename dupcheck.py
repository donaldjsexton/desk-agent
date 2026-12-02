#!/usr/bin/env python3 -I
"""dupcheck.py POST_ID [days=60]: flag posts with similar caption or shared photos. Advisory only."""
import sys,subprocess,json
sys.path.insert(0,"/home/agent/desk")
import embedtools as E
pid=int(sys.argv[1]);days=int(sys.argv[2]) if len(sys.argv)>2 else 60
q=lambda s:subprocess.run(["psql","-d","brain","-At","-F","\x1f","-c",s],capture_output=True,text=True).stdout.splitlines()
me=q(f"select id,left(replace(caption,E'\\n',' '),1500),array_to_string(images,',') from posts where id={pid}")[0].split("\x1f")
rows=[r.split("\x1f") for r in q(f"select id,left(replace(caption,E'\\n',' '),1500),array_to_string(images,','),status from posts where id<>{pid} and status in ('published','approved','draft') and coalesce(scheduled_at,created_at)>now()-interval '{days} days'")]
vs=E.embed([me[1]]+[r[1] for r in rows]);mine=set(me[2].split(","))-{""}
for r,v in zip(rows,vs[1:]):
    s=E.cos(vs[0],v);sh=len(mine&set(r[2].split(",")))
    if s>0.85 or sh>=2:print(f"post {r[0]} ({r[3]}): caption sim {s:.2f}, shared photos {sh}")
print("checked",len(rows),"posts")
