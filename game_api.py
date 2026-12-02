"""Brain JRPG API (read-only for chunk 1). Mounted into app.py; auth handled by app middleware."""
import psycopg
from fastapi import APIRouter

router = APIRouter(prefix="/api/game")
KINDS = ["person", "preference", "system", "howto", "project"]


def _db():
    return psycopg.connect("dbname=brain", autocommit=True)


@router.get("/world")
def world():
    with _db() as c:
        rows = c.execute("SELECT kind,count(*) FROM memories WHERE deleted_at IS NULL GROUP BY 1").fetchall()
    counts = {k: n for k, n in rows}
    return {"kinds": [{"kind": k, "count": counts.get(k, 0)} for k in KINDS]}


@router.get("/room/{kind}")
def room(kind: str, page: int = 0, per: int = 6):
    if kind not in KINDS:
        return {"error": "unknown kind"}
    per = max(1, min(per, 12))
    with _db() as c:
        total = c.execute("SELECT count(*) FROM memories WHERE kind=%s AND deleted_at IS NULL", (kind,)).fetchone()[0]
        rows = c.execute(
            "SELECT id,title,body,tags,created_at FROM memories WHERE kind=%s AND deleted_at IS NULL "
            "ORDER BY id DESC OFFSET %s LIMIT %s", (kind, max(page, 0) * per, per)).fetchall()
    return {"kind": kind, "page": page, "total": total, "pages": (total + per - 1) // per,
            "npcs": [{"id": r[0], "title": r[1], "body": r[2][:1200], "tags": r[3] or [], "date": r[4].date().isoformat()} for r in rows]}


from pathlib import Path
from fastapi.responses import FileResponse
page_router = APIRouter()


@page_router.get("/game")
@page_router.get("/game/")
def game_page():
    return FileResponse(Path(__file__).parent / "static/game/index.html", headers={"Cache-Control": "no-cache"})


# ---------------- chunk 2: combat ----------------
import json as _json
import random as _random
import subprocess as _sp

_PY = "/home/agent/.local/share/brain/venv/bin/python"
_EMB = "/home/agent/.local/share/brain/embed.py"
ELEMENT = {"person": "Spirit", "preference": "Light", "system": "Steel", "howto": "Arcane", "project": "Earth"}


def _embed(text: str):
    r = _sp.run([_PY, _EMB], input=_json.dumps([text]), capture_output=True, text=True, timeout=60)
    return _json.loads(r.stdout)[0]


def _vec(v):
    return "[" + ",".join(str(x) for x in v) + "]"


@router.get("/enemy")
def enemy(level: int = 1):
    """A wandering memory-monster. HP scales with body length and hero level."""
    with _db() as c:
        r = c.execute("SELECT id,kind,title,length(body) FROM memories WHERE deleted_at IS NULL AND embedding IS NOT NULL "
                      "ORDER BY random() LIMIT 1").fetchone()
    hp = 30 + min(r[3] // 20, 90) + level * 4
    return {"id": r[0], "kind": r[1], "name": r[2][:34], "element": ELEMENT[r[1]], "hp": hp, "atk": 4 + level + _random.randint(0, 4)}


import re as _re, urllib.request as _ur, urllib.parse as _up, uuid as _uuid
_WCACHE = {}
_RIDDLES = {}
_UA = {"User-Agent": "BrainQuest/1.0 (personal game)"}
TOPICS = ["Lighthouse", "Compass", "Volcano", "Printing press", "Honey bee", "Rainbow", "Telescope", "Octopus", "Glacier",
          "Pendulum clock", "Piano", "Manatee", "Hurricane", "American alligator", "Brown pelican", "Space Shuttle", "Submarine",
          "Hot air balloon", "Tornado", "Sundial", "Windmill", "Aurora", "Coral reef", "Bat", "Magnet", "Lens", "Typewriter"]


def _get(url):
    req = _ur.Request(url, headers=_UA)
    return _json.loads(_ur.urlopen(req, timeout=8).read())


def lookup_wiki(q: str):
    """Really look the term up on Wikipedia: search -> top page summary."""
    key = q.lower().strip()
    if key in _WCACHE:
        return _WCACHE[key]
    out = None
    try:
        sr = _get("https://en.wikipedia.org/w/api.php?action=query&list=search&srlimit=1&format=json&srsearch=" + _up.quote(q))
        hits = sr.get("query", {}).get("search", [])
        if hits:
            t = hits[0]["title"]
            d = _get("https://en.wikipedia.org/api/rest_v1/page/summary/" + _up.quote(t.replace(" ", "_"), safe=""))
            if d.get("type") == "standard" and d.get("extract"):
                out = {"title": d["title"], "extract": d["extract"], "qid": d.get("wikibase_item", ""),
                       "url": d.get("content_urls", {}).get("desktop", {}).get("page", "")}
    except Exception:
        out = None
    if out:
        _WCACHE[key] = out
    return out


def _echo(v):
    with _db() as c:
        return c.execute("SELECT id,kind,title,1-(embedding <=> %s::vector) s FROM memories WHERE deleted_at IS NULL AND "
                         "embedding IS NOT NULL ORDER BY embedding <=> %s::vector LIMIT 1", (v, v)).fetchone()


@router.get("/lookup")
def lookup(q: str):
    w = lookup_wiki(q.strip()[:80])
    return w or {"error": "not found"}


import html as _html, base64 as _base64
_SCACHE = {}
QUESTS = [
    {"id": 1, "name": "The Marketing Map", "goal": "Best marketing process for AI-assisted photography businesses in 2026"},
    {"id": 2, "name": "Beyond the Venue", "goal": "How wedding photographers get bookings without venue or vendor referrals"},
    {"id": 3, "name": "The Local Crowd", "goal": "How local photographers use Facebook groups and Instagram to get portrait clients in Tampa Bay"},
    {"id": 4, "name": "Closing the Sale", "goal": "In-person sales workflow for portrait photographers with Pic-Time"},
]


def _claude_search(q: str, n: int = 5):
    """Real web search through the claude CLI's WebSearch tool (haiku, ~20s)."""
    prompt = (f"Web search: {q}. Reply ONLY as a JSON array of {n} objects {{title,url,snippet}} taken from the real search results, "
              "snippet max 200 chars, no prose, no code fence.")
    r = _sp.run(["claude", "-p", "--model", "haiku", "--allowedTools", "WebSearch", "--", prompt],
                capture_output=True, text=True, timeout=100, cwd="/tmp")
    t = r.stdout
    arr = _json.loads(t[t.index("["): t.rindex("]") + 1])
    return [{"title": str(x.get("title", ""))[:90], "url": str(x.get("url", "")), "snippet": str(x.get("snippet", ""))[:220]}
            for x in arr if x.get("url")][:n]


def web_search(q: str, n: int = 5):
    """Real web search. Returns [{title,url,snippet}]."""
    key = q.lower().strip()
    if key in _SCACHE:
        return _SCACHE[key]
    try:
        out = _claude_search(q, n)
        if out:
            _SCACHE[key] = out
            return out
    except Exception:
        pass
    out = []
    try:
        h = _sp.run(["curl", "-s", "-m", "12", "-A", "Mozilla/5.0 (X11; Linux x86_64; rv:120.0) Gecko/20100101 Firefox/120.0",
                     "-H", "Accept-Language: en-US,en;q=0.9",
                     "https://www.bing.com/search?form=QBLH&q=" + _up.quote(q)], capture_output=True, text=True, timeout=15).stdout
        tag = lambda t: _html.unescape(_re.sub(r"<[^>]+>", "", t)).replace("\xa0", " ").strip()
        for m in _re.finditer(r'<li class="b_algo".*?</li>', h, _re.S):
            blk = m.group(0)
            t = _re.search(r'<h2[^>]*><a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', blk, _re.S)
            if not t:
                continue
            u = _html.unescape(t.group(1))
            mu = _re.search(r"[?&]u=a1([A-Za-z0-9_\-]+)", u)
            if mu:
                try:
                    b64 = mu.group(1)
                    u = _base64.urlsafe_b64decode(b64 + "=" * (-len(b64) % 4)).decode()
                except Exception:
                    pass
            sn = _re.search(r"<p[^>]*>(.*?)</p>", blk, _re.S)
            out.append({"title": tag(t.group(2))[:90], "url": u, "snippet": tag(sn.group(1))[:220] if sn else ""})
            if len(out) >= n:
                break
    except Exception:
        out = []
    if out:
        _SCACHE[key] = out
    return out


def _cos(a, b):
    d = sum(x * y for x, y in zip(a, b))
    return d / ((sum(x * x for x in a) ** .5) * (sum(y * y for y in b) ** .5) or 1)


@router.get("/quests")
def quests():
    return QUESTS


@router.get("/summon")
def summon(q: str, enemy_id: int = 0, goal: str = ""):
    """Summon = a real web search for the spoken term. Relevance of the results sets the damage."""
    q = q.strip()[:100]
    if not q:
        return {"error": "empty"}
    res = web_search(q)
    if not res:
        return {"fizzle": True, "why": "The search came back empty. Try other words."}
    blob = q + ". " + " ".join(r["title"] + ". " + r["snippet"] for r in res[:4])
    v = _embed(blob[:700])
    es = None
    if goal:
        es = _cos(v, _embed(goal[:300]))
        dmg = max(4, min(60, round((es - 0.35) * 220)))
    else:
        with _db() as c:
            row = c.execute("SELECT 1-(embedding <=> %s::vector) FROM memories WHERE id=%s", (_vec(v), enemy_id)).fetchone() if enemy_id else None
        es = float(row[0]) if row else 0.3
        dmg = max(6, round(8 + max(0, es - 0.25) * 150)) * (2 if es >= 0.5 else 1)
        dmg = min(120, dmg)
    e = _echo(_vec(v))
    return {"query": q, "results": res, "echo": e[2][:34], "element": ELEMENT[e[1]], "sim": round(es, 2),
            "weak": (not goal) and es >= 0.5, "damage": dmg, "fizzle": False}


@router.post("/quest/complete")
def quest_complete(body: dict):
    goal = str(body.get("goal", ""))[:200]
    finds = body.get("finds", [])[:12]
    lines = [f"Quest goal: {goal}", "Found in the game (real web searches):"]
    seen = set()
    for f in finds:
        lines.append(f"\nSearch: {f.get('query','')}")
        for r in f.get("results", [])[:4]:
            if r.get("url") in seen:
                continue
            seen.add(r.get("url"))
            lines.append(f"- {r.get('title','')} ({r.get('url','')}): {r.get('snippet','')}")
    r = _sp.run(["/home/agent/.local/bin/brain", "save", "howto", "Quest findings: " + goal[:80], "\n".join(lines)[:6000], "game,quest,research"],
                capture_output=True, text=True, timeout=60)
    return {"saved": r.returncode == 0, "out": r.stdout[-80:]}


def _mask(text, title):
    text = _re.sub(r"\s*\([^)]*\)", "", text)
    for w in _re.split(r"\W+", title):
        if len(w) >= 3:
            text = _re.sub(r"(?i)\b" + _re.escape(w[:max(3, len(w) - 2)]) + r"\w*", "_____", text)
    sents = _re.split(r"(?<=[.!?])\s+", text)
    return " ".join(sents[:2])[:260]


@router.get("/riddle")
def riddle(skip: str = ""):
    done = set(x for x in skip.split(",") if x)
    pool = [t for t in TOPICS if t not in done]
    _random.shuffle(pool)
    for t in pool:
        w = lookup_wiki(t)
        if w:
            rid = _uuid.uuid4().hex[:10]
            _RIDDLES[rid] = w
            return {"rid": rid, "topic": t, "clue": _mask(w["extract"], w["title"]), "letters": len(w["title"]),
                    "hint": w["title"][0]}
    return {"error": "no riddle"}


@router.get("/answer")
def answer(rid: str, q: str):
    w = _RIDDLES.get(rid)
    if not w:
        return {"error": "expired"}
    a = lookup_wiki(q.strip()[:80])
    if not a:
        return {"correct": False, "found": None, "damage": 0}
    ok = (a["qid"] and a["qid"] == w["qid"]) or a["title"].lower() == w["title"].lower()
    va, vb = _embed(a["extract"][:400]), _embed(w["extract"][:400])
    sim = sum(x * y for x, y in zip(va, vb))
    sim = sim / ((sum(x * x for x in va) ** .5) * (sum(y * y for y in vb) ** .5) or 1)
    return {"correct": bool(ok), "found": a["title"], "found_text": a["extract"][:200], "sim": round(sim, 2),
            "close": sim >= 0.6, "answer": w["title"] if ok else None, "text": w["extract"][:260] if ok else None}
