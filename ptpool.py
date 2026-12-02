#!/home/agent/desk/venv/bin/python3
"""Build post_pool from Pic-Time gallery list (state/out/galleries.json). Public gallery pages expose the cover CDN URL."""
import json,re,subprocess,sys,psycopg
from concurrent.futures import ThreadPoolExecutor
G=json.load(open('/home/agent/desk/state/out/galleries.json'))
def slug(n): return re.sub(r'-+','-',re.sub(r'[^a-z0-9]+','-',n.lower().replace('&','').replace("'",''))).strip('-')
def look(g):
    n,d=g;s=slug(n)
    h=subprocess.run(['curl','-sL','--max-time','20',f'https://donaldsextonphotography.pic-time.com/client/{s}'],capture_output=True,text=True).stdout
    m=re.search(r'og:image" content="(https://[^"?]+/pictures/(\d+/\d+/\d+)/homepage/)smallres/homepage\.jpg',h)
    return (n,d,s,m.group(2).replace('/','') if m else None,m.group(1)+'homepage.jpg' if m else None)
with psycopg.connect('dbname=brain',autocommit=True) as c:
    c.execute("create table if not exists post_pool(id serial primary key,name text,shot_on text,slug text unique,pid text,cover_url text,state text default 'new',post_id int)")
    with ThreadPoolExecutor(8) as ex: R=list(ex.map(look,G))
    ok=0
    for n,d,s,p,u in R:
        if u: ok+=1;c.execute("insert into post_pool(name,shot_on,slug,pid,cover_url) values(%s,%s,%s,%s,%s) on conflict(slug) do nothing",(n,d,s,p,u))
    print(len(R),'galleries,',ok,'with covers')
