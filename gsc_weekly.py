#!/usr/bin/env python3
"""Weekly Search Console pull via API. Writes ~/Documents/gsc-weekly-latest.md and saves a brain note.
Compares last 28 days (ending 3 days ago, GSC lag) vs the prior 28. Clicks are the reliable metric."""
import json, subprocess, datetime as dt, urllib.parse, collections, os
ACC="donald@donaldsextonphotography.com"
SITES=["https://www.donaldsextonphotography.com/","https://donaldsextonphotography.com/"]
def q(site, start, end, dims, limit=500):
    url="https://www.googleapis.com/webmasters/v3/sites/%s/searchAnalytics/query"%urllib.parse.quote(site,safe="")
    body=json.dumps({"startDate":str(start),"endDate":str(end),"dimensions":dims,"rowLimit":limit})
    r=subprocess.run(["google-agent","api",ACC,url,"-X","POST","-d",body],capture_output=True,text=True)
    try: return json.loads(r.stdout).get("rows",[])
    except Exception: return []
def merge(start,end,dims):
    m=collections.defaultdict(lambda:[0,0,0.0])
    for s in SITES:
        for r in q(s,start,end,dims):
            k=tuple(r["keys"]); a=m[k]; a[0]+=r["clicks"]; a[1]+=r["impressions"]; a[2]+=r["position"]*r["impressions"]
    return {k:(c,i,(p/i if i else 0)) for k,(c,i,p) in m.items()}
t=dt.date.today()-dt.timedelta(days=3)
cur=(t-dt.timedelta(days=27),t); prv=(cur[0]-dt.timedelta(days=28),cur[0]-dt.timedelta(days=1))
pc,pp=merge(*cur,["page"]),merge(*prv,["page"])
qc=merge(*cur,["query"])
out=[f"# Search Console weekly ({cur[0]} to {cur[1]}, vs prior 28 days)\n"]
tc=sum(v[0] for v in pc.values()); tp=sum(v[0] for v in pp.values())
ti=sum(v[1] for v in pc.values())
out.append(f"Clicks {tc} (prior {tp}), impressions {ti}.\n")
out.append("## Top pages (clicks now / prior, avg pos)")
for k,v in sorted(pc.items(),key=lambda x:-x[1][0])[:12]:
    out.append(f"- {k[0].replace('https://','')}: {v[0]} / {pp.get(k,(0,))[0]}, pos {v[2]:.1f}, impr {v[1]}")
out.append("\n## Striking distance (pos 8-20, 20+ impressions): improve these pages/queries")
sd=[(k,v) for k,v in qc.items() if 8<=v[2]<=20 and v[1]>=20]
for k,v in sorted(sd,key=lambda x:-x[1][1])[:15]:
    out.append(f"- \"{k[0]}\": impr {v[1]}, clicks {v[0]}, pos {v[2]:.1f}")
out.append("\n## Pages with impressions but 0 clicks (50+ impr)")
for k,v in sorted(pc.items(),key=lambda x:-x[1][1]):
    if v[0]==0 and v[1]>=50: out.append(f"- {k[0].replace('https://','')}: impr {v[1]}, pos {v[2]:.1f}")
out.append("\n## Blog/post pages (new content check)")
for k,v in sorted(pc.items(),key=lambda x:-x[1][1]):
    if "/blog" in k[0] or "/journal" in k[0] or "/posts" in k[0]: out.append(f"- {k[0].replace('https://','')}: clicks {v[0]}, impr {v[1]}, pos {v[2]:.1f}")
txt="\n".join(out)
open(os.path.expanduser("~/Documents/gsc-weekly-latest.md"),"w").write(txt+"\n")
subprocess.run(["brain","save","howto",f"GSC weekly {t}",txt[:1500],"gsc,seo,weekly"])
print(txt)
