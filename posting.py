"""Posting engine: Pic-Time pool -> drafts -> approved -> Facebook + website.
Used by app.py (reject hook) and by desk-publisher.service (tick loop)."""
import base64, json, subprocess, time, uuid, re, datetime as dt
from pathlib import Path
from zoneinfo import ZoneInfo
import psycopg, requests

HOME = Path.home()
STATE = HOME / "desk/state"
POSTS = STATE / "posts"
TZ = ZoneInfo("America/New_York")
SLOT_HOUR = 18         # daily gallery slot, 18:00 Eastern (Donald 2026-11-25: evening gallery; its Reel posts at noon same day)
HORIZON = 7             # keep this many upcoming days filled with drafts/approved posts
SITE = "https://donaldsextonphotography.com"
PLATFORMS = ["facebook", "website", "instagram"]
GRAPH = "https://graph.facebook.com/v27.0"


def db():
    return psycopg.connect("dbname=brain", autocommit=True)


# ---------- content ----------
HASHTAGS = "#clearwaterphotographer #tampabayphotographer #floridaphotographer #clearwaterfl #donaldsextonphotography"


def with_tags(text):
    """Hashtags for Facebook/Instagram only (not the website posts). Skip if the caption already has any."""
    return text if "#" in text else f"{text}\n\n{HASHTAGS}"


def caption_for(name, shot_on):
    """Neutral on purpose: the gallery name is all we know. Never guess the kind of shoot (wedding/family/etc.);
    Donald edits the caption on the card or supplies details."""
    first = name.split(" - ")[0]
    return (f"{first}. A few favorites from the gallery. "
            "Photographed by Donald Sexton Photography, Clearwater, FL.")


def fetch_cover(row):
    """Download the 2400px public cover to state/posts and return its path."""
    POSTS.mkdir(exist_ok=True)
    p = POSTS / f"pt-{row['slug']}-{uuid.uuid4().hex[:6]}.jpg"
    r = requests.get(row["cover_url"], timeout=60)
    r.raise_for_status()
    p.write_bytes(r.content)
    return str(p)


def slot_time(day):
    return dt.datetime.combine(day, dt.time(SLOT_HOUR), TZ)


def new_draft(c, at, note=None):
    """DISABLED 2026-11-25 (Donald: no one-photo posts, 'dozens of times'): placeholder 1-photo drafts are never created.
    The Photo agent builds full 8-10 photo posts before inserting. Returns None always."""
    return None
    c.row_factory = psycopg.rows.dict_row
    row = c.execute("select * from post_pool where state='new' order by id limit 1").fetchone()
    c.row_factory = psycopg.rows.tuple_row
    if not row:
        return None
    img = fetch_cover(row)
    pid = c.execute("insert into posts(platforms,caption,images,link,scheduled_at,note) values (%s,%s,%s,%s,%s,%s) returning id",
                    (PLATFORMS, caption_for(row["name"], row["shot_on"]), [img], None, at,
                     (note or f"From Pic-Time gallery: {row['name']} ({row['shot_on']}). Client photo, approve only if OK to share.") + f" [NEEDS UPGRADE: gallery={row['slug']}; 8-10 photos + specific caption + title + 300-word body]")).fetchone()[0]
    c.execute("update post_pool set state='used', post_id=%s where id=%s", (pid, row["id"]))
    return pid


def replace_slot(c, post_id):
    """A post was rejected: queue a replacement in the same slot immediately."""
    at = c.execute("select scheduled_at from posts where id=%s", (post_id,)).fetchone()
    at = at[0] if at else None
    if at is None:
        at = dt.datetime.now(TZ)
    n = new_draft(c, at, note="Replacement for a rejected post.")
    if n is None:
        notify("Desk posts", "A post was rejected. Photo agent: queue a full 8-10 photo replacement for that slot.")
    return n


def refill(c):
    """Keep HORIZON upcoming days covered: every day has at least one live (draft/approved) post."""
    today = dt.datetime.now(TZ).date()
    made = 0
    for k in range(1, HORIZON + 1):
        day = today + dt.timedelta(days=k)
        lo, hi = slot_time(day).replace(hour=0), slot_time(day).replace(hour=23, minute=59)
        have = c.execute("select count(*) from posts where scheduled_at between %s and %s and status in ('draft','approved','published','manual')",
                         (lo, hi)).fetchone()[0]
        if not have:
            if new_draft(c, slot_time(day)) is None:
                print("pool empty; upcoming days have no post queued", flush=True)
                break
            made += 1
    return made


# ---------- publishing ----------
def meta():
    return json.loads((STATE / "secrets/meta.json").read_text())


def publish_facebook(p):
    m = meta()
    cap = with_tags(p["caption"])
    msg = cap if not p["link"] else f'{cap}\n{p["link"]}'
    tok = m["page_token"]
    def chk(r):
        j = r.json()
        if r.status_code != 200 or "error" in j:
            raise RuntimeError("facebook: " + json.dumps(j.get("error", j))[:300])
        return j
    if len(p["images"]) > 1:   # album-style post: upload unpublished, then attach all to one feed post
        ids = []
        for img in p["images"]:
            with open(img, "rb") as f:
                ids.append(chk(requests.post(f"{GRAPH}/{m['page_id']}/photos", data={"published": "false", "access_token": tok},
                                             files={"source": f}, timeout=120))["id"])
            time.sleep(1.5)
        data = {"message": msg, "access_token": tok}
        for i, pid in enumerate(ids):
            data[f"attached_media[{i}]"] = json.dumps({"media_fbid": pid})
        j = chk(requests.post(f"{GRAPH}/{m['page_id']}/feed", data=data, timeout=60))
    elif p["images"]:
        with open(p["images"][0], "rb") as f:
            j = chk(requests.post(f"{GRAPH}/{m['page_id']}/photos", data={"caption": msg, "published": "true", "access_token": tok},
                                  files={"source": f}, timeout=120))
    else:
        j = chk(requests.post(f"{GRAPH}/{m['page_id']}/feed", data={"message": msg, "access_token": tok}, timeout=60))
    return j.get("post_id") or j.get("id")


def mcp(tool, args, _id=[0]):
    tok = (HOME / ".config/dsp-mcp/token").read_text().strip()
    _id[0] += 1
    r = requests.post(f"{SITE}/mcp/cms", timeout=120, headers={
        "Authorization": f"Bearer {tok}", "Accept": "application/json, text/event-stream", "User-Agent": "curl/8"},
        json={"jsonrpc": "2.0", "id": _id[0], "method": "tools/call", "params": {"name": tool, "arguments": args}})
    j = r.json()
    if "error" in j:
        raise RuntimeError(f"site {tool}: {j['error']}")
    res = j["result"]
    txt = res["content"][0]["text"] if res.get("content") else "{}"
    if res.get("isError"):
        raise RuntimeError(f"site {tool}: {txt[:300]}")
    try:
        return json.loads(txt)
    except Exception:
        return {"text": txt}


def _find(o, *keys):
    if isinstance(o, dict):
        for k in keys:
            if k in o and o[k] is not None:
                return o[k]
        for v in o.values():
            r = _find(v, *keys)
            if r is not None:
                return r
    return None


def _url(o):
    """Find a media URL in an MCP upload response."""
    v = _find(o, "url", "public_url", "src", "path")
    if v and str(v).startswith("/"):
        v = SITE + v
    return v


def publish_website(p):
    title = p.get("title") or re.split(r"[.!?]", p["caption"])[0][:120] or "From the studio"
    alt = "Photo by Donald Sexton Photography, Clearwater, FL"
    mids, urls = [], []
    for img in map(Path, p["images"]):
        up = mcp("upload_media", {"filename": img.name, "content_base64": base64.b64encode(img.read_bytes()).decode(),
                                  "alt_text": alt, "idempotency_key": f"desk-post-{p['id']}-{img.stem}"[:128]})
        mids.append(int(_find(up, "media_id", "id")))
        urls.append(_url(up))
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:80]
    dr = mcp("create_draft_story", {"title": title, "slug": slug, "excerpt": p["caption"][:300],
                                    "body": p.get("body") or p["caption"]})
    sid = int(_find(dr, "id"))
    for m in mids:
        mcp("attach_media", {"media_id": m, "owner_type": "story", "owner_id": sid})
    mcp("update_draft_story", {"story_id": sid, "hero_media_id": mids[0],
                               "gallery": [{"media_id": m, "alt_text": alt} for m in mids]})
    mcp("publish_story", {"story_id": sid})
    return f"{SITE}/weddings/{slug}"


def publish_journal(p):
    title = p.get("title") or re.split(r"[.!?]", p["caption"])[0][:120]
    alt = p.get("alt") or "Photo by Donald Sexton Photography, Clearwater, FL"
    mids, urls = [], []
    for img in map(Path, p["images"]):
        up = mcp("upload_media", {"filename": img.name, "content_base64": base64.b64encode(img.read_bytes()).decode(),
                                  "alt_text": alt, "idempotency_key": f"desk-post-{p['id']}-{img.stem}"[:128]})
        mids.append(int(_find(up, "media_id", "id")))
        urls.append(_url(up))
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:80]
    args = {"title": title, "slug": slug, "post_type": p.get("post_type") or "advice", "excerpt": p["caption"][:300],
            "body": p.get("body") or p["caption"], "seo_description": (p.get("seo_description") or p["caption"])[:300]}
    if mids:
        args["hero_media_id"] = mids[0]
    dr = mcp("create_draft_journal_post", args)
    jid = int(_find(dr, "id", "post_id"))
    mcp("publish_journal_post", {"post_id": jid})
    return f"{SITE}/journal/{slug}"


def _cdn_url(img):
    """IG needs a public image URL. Pic-Time pulls keep their CDN base in state/pt/<gallery>/base.txt;
    file names end in -<photoid>.jpg."""
    m = re.search(r"(\d{9,})\.jpg$", str(img))
    if m:
        for b in (STATE / "pt").glob("*/base.txt"):
            if (b.parent / f"{m.group(1)}.jpg").exists():
                return f"{b.read_text().strip()}/{m.group(1)}.jpg"
    m = re.match(r"pt-(.+)-[0-9a-f]{6}\.jpg$", Path(img).name)
    if m:
        with db() as c:
            r = c.execute("select cover_url from post_pool where slug=%s", (m.group(1),)).fetchone()
        if r:
            return r[0]
    # fallback: local file (ads etc). Upload as an UNPUBLISHED Page photo and use its hosted image URL.
    m = meta()
    tok = m["page_token"]
    with open(img, "rb") as f:
        r = requests.post(f"{GRAPH}/{m['page_id']}/photos", data={"published": "false", "access_token": tok}, files={"source": f}, timeout=120).json()
    if "id" not in r:
        raise RuntimeError("instagram: could not host image: " + json.dumps(r)[:200])
    g = requests.get(f"{GRAPH}/{r['id']}", params={"fields": "images", "access_token": tok}, timeout=30).json()
    if not g.get("images"):
        raise RuntimeError("instagram: hosted image has no URL: " + json.dumps(g)[:200])
    return g["images"][0]["source"]


def publish_instagram(p):
    """Instagram via system-user token. IG needs public image URLs, so reuse the website media upload."""
    m = meta()
    ig, tok = m["ig_user_id"], m["ig_token"]
    if not p["images"]:
        raise RuntimeError("instagram: needs at least one image")
    def chk(r):
        j = r.json()
        if r.status_code != 200 or "error" in j:
            raise RuntimeError("instagram: " + json.dumps(j.get("error", j))[:300])
        return j
    def wait(cid):
        for _ in range(30):
            st = chk(requests.get(f"{GRAPH}/{cid}", params={"fields": "status_code", "access_token": tok}, timeout=30)).get("status_code")
            if st == "FINISHED":
                return
            if st in ("ERROR", "EXPIRED"):
                raise RuntimeError(f"instagram: container {st}")
            time.sleep(3)
        raise RuntimeError("instagram: container timed out")
    urls = p.get("_urls") or [_cdn_url(img) for img in map(Path, p["images"][:10])]
    if len(urls) == 1:
        c = chk(requests.post(f"{GRAPH}/{ig}/media", data={"image_url": urls[0], "caption": with_tags(p.get("ig_caption") or p["caption"]), "access_token": tok}, timeout=60))["id"]
    else:
        kids = []
        for u in urls:
            k = chk(requests.post(f"{GRAPH}/{ig}/media", data={"image_url": u, "is_carousel_item": "true", "access_token": tok}, timeout=60))["id"]
            wait(k)
            kids.append(k)
        c = chk(requests.post(f"{GRAPH}/{ig}/media", data={"media_type": "CAROUSEL", "children": ",".join(kids),
                                                          "caption": with_tags(p.get("ig_caption") or p["caption"]), "access_token": tok}, timeout=60))["id"]
    wait(c)
    return chk(requests.post(f"{GRAPH}/{ig}/media_publish", data={"creation_id": c, "access_token": tok}, timeout=60))["id"]


def publish_reel(p):
    """Reel row: link = path of the mp4 in state/posts, caption = caption. Posts to FB + IG via post_reel.py."""
    import shutil
    src = Path(p["link"])
    name = f"{uuid.uuid4().hex[:16]}-reel-{p['id']}.mp4"
    shutil.copy(src, STATE / "public" / name)
    capf = STATE / "out" / f"reelcap-{p['id']}.txt"
    capf.write_text(p["caption"])
    r = subprocess.run([str(Path.home() / "desk/venv/bin/python"), str(Path.home() / "desk/post_reel.py"), name, str(capf)], capture_output=True, text=True, cwd=str(Path.home() / "desk"))
    last = (r.stdout.strip().splitlines() or [""])[-1]
    try:
        out = json.loads(last)
    except Exception:
        out = {}
    if not (out.get("fb") and out.get("ig")):
        raise RuntimeError(f"reel incomplete {out} {r.stderr[-200:]}")
    return out


PUB = {"reel": publish_reel, "facebook": publish_facebook, "website": publish_website, "instagram": publish_instagram}


def notify(title, body, key=None, hours=24):
    """Push, at most once per `key` per `hours` (default: once a day per message). Never spam."""
    key = key or title + body[:40]
    with db() as c:
        c.execute("create table if not exists notif_log(key text primary key, at timestamptz)")
        if c.execute("select 1 from notif_log where key=%s and at > now() - make_interval(hours => %s)", (key, hours)).fetchone():
            return
        c.execute("insert into notif_log(key,at) values (%s,now()) on conflict (key) do update set at=now()", (key,))
        c.execute("create table if not exists notifications(id serial primary key, at timestamptz default now(), title text, body text, seen boolean default false)")
        c.execute("insert into notifications(title,body) values (%s,%s)", (title, body))
    try:
        from pywebpush import webpush
        with db() as c:
            subs = c.execute("select endpoint, sub from desk_push").fetchall()
        for ep, sub in subs:
            try:
                webpush(subscription_info=sub, data=json.dumps({"title": title, "body": body}),
                        vapid_private_key=str(STATE / "vapid_private.pem"), vapid_claims={"sub": "mailto:desk@example.com"}, ttl=3600)
            except Exception as e:
                print("push fail", str(e)[:100], flush=True)
    except Exception as e:
        print("notify error", e, flush=True)


def publish_post(c, pid):
    cols = "id,platforms,caption,images,link,result,title,body,kind,post_type,seo_description,ig_caption"
    r = c.execute(f"select {cols} from posts where id=%s", (pid,)).fetchone()
    p = dict(zip(cols.split(","), r))
    done = json.loads(p["result"]) if p["result"] and p["result"].startswith("{") else {}
    errs = []
    # HARDENING (Donald 2026-11-24): never publish thin posts, and know every photo's public link before sending anywhere.
    note = (c.execute("select coalesce(note,'') from posts where id=%s", (pid,)).fetchone() or [""])[0]
    imgs = list(p["images"] or [])
    is_ad = "[ad]" in note.lower() or p.get("kind") == "reel"
    if not done and not is_ad and len(imgs) < 8:
        c.execute("update posts set status='failed', note=coalesce(note,'')||%s where id=%s", (f" | BLOCKED: only {len(imgs)} photo(s), need 8+ (add [ad] to note for a designed ad graphic)", pid))
        notify("Post blocked", f"Post {pid} has only {len(imgs)} photos", key=f"thin{pid}")
        return
    if "instagram" in p["platforms"] and "instagram" not in done and imgs:
        try:
            links = [_cdn_url(i) for i in imgs[:10]]
            done["photo_urls"] = links
            p["_urls"] = links
            c.execute("update posts set result=%s where id=%s", (json.dumps(done), pid))
        except Exception as e:
            c.execute("update posts set status='failed', note=coalesce(note,'')||%s where id=%s", (f" | BLOCKED before any publish: photo link problem: {str(e)[:200]}", pid))
            notify("Post blocked", f"Post {pid}: photo link problem", key=f"link{pid}")
            return
    for pl in p["platforms"]:
        if pl in done or pl not in PUB:
            continue
        try:
            done[pl] = (publish_journal if pl == "website" and p.get("kind") == "journal" else PUB[pl])(p)
        except Exception as e:
            errs.append(f"{pl}: {e}")
        c.execute("update posts set result=%s where id=%s", (json.dumps(done), pid))
    manual = [pl for pl in p["platforms"] if pl not in PUB and pl not in done]
    if manual and not errs:
        c.execute("update posts set status='manual', decided_at=now(), note=coalesce(note,'')||%s where id=%s", (" | publish by hand: " + ", ".join(manual), pid))
        notify("Post needs manual publishing", f"Post {pid}: {', '.join(manual)}", key=f"manual{pid}")
        return
    if errs:
        c.execute("update posts set status='failed', note=coalesce(note,'')||%s where id=%s", (" | " + "; ".join(errs)[:400], pid))
        notify("Post failed", "; ".join(errs)[:150])
    else:
        c.execute("update posts set status='published', decided_at=now() where id=%s", (pid,))


def tick():
    with db() as c:
        for (pid,) in c.execute("select id from posts where status='approved' and (scheduled_at is null or scheduled_at <= now()) order by scheduled_at").fetchall():
            publish_post(c, pid)
        refill(c)
        try:
            import emailer
            emailer.fill(c); emailer.approve(c); emailer.send_due(c)
        except Exception as e:
            print("emailer error", e, flush=True)
        # autonomy (Donald 2026-11-23: routine approvals not needed): drafts due within 20h are auto-approved; he can still edit/reject until then
        for (pid,) in c.execute("select id from posts where status='draft' and scheduled_at between now() and now() + interval '20 hours' and (kind='reel' or coalesce(array_length(images,1),0) >= 8) and caption not like '%A few favorites from the gallery%' and (kind in ('journal','reel') or length(coalesce(body,'')) >= 1200)").fetchall():
            c.execute("update posts set status='approved', decided_at=now(), note=coalesce(note,'')||' [auto-approved]' where id=%s", (pid,))
        # watchdog: heartbeat log must be fresh (hourly timer), otherwise the checker itself died
        try:
            age = time.time() - (STATE / "heartbeat.log").stat().st_mtime
            if age > 3 * 3600:
                notify("Desk watchdog", "The hourly heartbeat has not run for over 3 hours.", key="hb-stale")
        except Exception:
            pass
        # heads-up: a post is due within 3h and still not approved
        due = c.execute("select id from posts where status='draft' and scheduled_at between now() and now() + interval '3 hours'").fetchall()
        for (pid,) in due:
            if not c.execute("select 1 from posts where id=%s and note like '%%[reminded]%%'", (pid,)).fetchone():
                c.execute("update posts set note=coalesce(note,'')||' [reminded]' where id=%s", (pid,))
                notify("Approve post", "A post is due in under 3 hours and still needs your approval.")


if __name__ == "__main__":
    while True:
        try:
            tick()
        except Exception as e:
            print("tick error", e, flush=True)
        time.sleep(60)
