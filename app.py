"""Desk: gated chat relay between a PWA and a long-lived headless Claude Code session.

Auth: every HTTP/WS request must carry a valid Cloudflare Access JWT for the allowed
email (the tunnel is always loopback, so source IP proves nothing). Run with
DESK_INSECURE_DEV=1 only for local tests on a port that is not tunnelled.
"""
import subprocess
import asyncio, json, os, shutil, time, uuid
from pathlib import Path

import httpx, jwt, psycopg
from fastapi import FastAPI, File, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

TEAM = os.environ.get("DESK_TEAM", "your-team")
EMAIL = os.environ.get("DESK_EMAIL", "you@example.com").lower()
AUD = os.environ.get("DESK_AUD", "")  # Access application AUD tag; checked when set
ORIGIN = os.environ.get("DESK_ORIGIN", "https://desk.tampaforge.dev")
DEV = os.environ.get("DESK_INSECURE_DEV") == "1"
HOME = Path.home()
STATE = HOME / "desk" / "state"
STATE.mkdir(exist_ok=True)
CLAUDE = shutil.which("claude") or str(HOME / ".local/bin/claude")
AGENTS = {
    "main": "",
    "dev": "FOCUS: you are the Development agent and the MAINTAINER of Donald's live sites (donaldsextonphotography.com, tampaforge.dev, desk.tampaforge.dev) and the Desk machine. "
           "Read ~/Documents/dev-maintainer-RUNBOOK.md first: it lists sites, access, the weekly check, what you may do without asking and what needs Donald's OK. "
           "Also coding, self-hosting, his developer growth. Background: ~/Documents/reference/chatgpt-developer-profile.md. Ignore photography business unless asked.",
    "jobs": "FOCUS: you are the Job Search agent. Scope: job applications, resume, interviews, recruiter replies. Background: brain recall "
            "'job search rules', ~/Documents/reference/chatgpt-developer-profile.md. Ignore photography business unless asked.",
    "research": "FOCUS: you are the Research agent. READ-ONLY by mandate: never send, post, spend, enter credentials, or edit other agents' files. "
                "Read ~/Documents/research-RUNBOOK.md first. Scope: outside-world watch, money view, life-admin drafts, deep dives on request, brain tidy (propose, never mass delete). "
                "Use WebSearch/curl and brain only; no Chrome, no xdotool. Output: ~/Documents/research/brief-YYYY-MM-DD.md.",
    "photo": "FOCUS: you are the Photography agent. Scope: Donald Sexton Photography: clients, reviews, posts, Pic-Time, galleries, pricing. "
             "Background: ~/Documents/reference/chatgpt-business-notes.md.",
}
CHANNELS = [b if a == "main" else f"{b}:{a}" for a in AGENTS for b in ("chat", "logs")] + ["chat:all"]


def agent_of(v):
    return v if v in AGENTS or v == "all" else "main"


def chan(agent, base="chat"):
    return base if agent == "main" else f"{base}:{agent}"
SYSTEM_NOTE = (
    "You are being chatted with through the Desk PWA at desk.tampaforge.dev by Donald. "
    "Keep replies short and plain. Standing rules still apply: no sends, spend or credential "
    "entry without asking in this chat first. Tool activity is shown to him separately. "
    "SCREEN CONTROL: if the file ~/desk/state/human_control exists, Donald is driving the desktop; "
    "do not use xdotool input (screenshots are fine) until it is gone. "
    "CONTEXT HYGIENE: your context is limited. Never print big outputs into it: redirect anything that may exceed "
    "~3 KB to a file under ~/desk/state/out/ and read it with head/tail/grep. For research, wide searches or "
    "multi-step work that would produce a lot of output, delegate to a subagent and use only its report. "
    "If a message starts with [Context handoff], it is your own notes from before an automatic context refresh: "
    "continue seamlessly, don't mention the refresh unless asked. Older detail is searchable with brain recall. "
    "TASK JOURNAL: when you start any multi-step job, write ~/desk/state/current_task.md (goal, steps done, next step, "
    "key paths/IDs) and update it after each meaningful step; empty it (truncate the file) when the job is finished or "
    "waiting only on Donald. After a refresh or restart the system re-injects this file and resumes you automatically."
)
def task_file(agent="main"):
    return STATE / ("current_task.md" if agent == "main" else f"current_task.{agent}.md")


TASK_FILE = task_file()


def task_text(agent="main"):
    try:
        return task_file(agent).read_text().strip()
    except Exception:
        return ""

CTX_WINDOW = int(os.environ.get("DESK_CTX_WINDOW", "200000"))
CTX_PCT = float(os.environ.get("DESK_CTX_PCT", "0.65"))
HANDOFF_PROMPT = (
    "[Internal: context refresh] Context is getting full and will be reset. Reply with ONLY a handoff note, no tools, "
    "using exactly these five headings in this order, dense, under 400 words total:\n"
    "STATUS: current task and where it stands (done vs staged vs live).\n"
    "DECISIONS: decisions and preferences from this session.\n"
    "OPEN: open items and next steps, with who/what each waits on.\n"
    "PATHS: exact file paths, IDs, commands that matter.\n"
    "TONE: one line on the tone/thread of the last few exchanges."
)
(STATE / "out").mkdir(exist_ok=True)

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
import game_api
app.include_router(game_api.router)
app.include_router(game_api.page_router)

try:
    A2A_TOKEN = (STATE / "secrets/a2a.token").read_text().strip()
except Exception:
    A2A_TOKEN = ""

# ---------- auth ----------
_jwks = {"t": 0, "keys": {}}


async def _keys():
    if time.time() - _jwks["t"] > 3600 or not _jwks["keys"]:
        async with httpx.AsyncClient(timeout=10) as c:
            r = await c.get(f"https://{TEAM}.cloudflareaccess.com/cdn-cgi/access/certs")
            r.raise_for_status()
        _jwks["keys"] = {k["kid"]: jwt.PyJWK(k).key for k in r.json()["keys"]}
        _jwks["t"] = time.time()
    return _jwks["keys"]


async def verify(headers, cookies) -> str:
    if DEV:
        return EMAIL
    tok = headers.get("cf-access-jwt-assertion") or cookies.get("CF_Authorization")
    if not tok:
        raise PermissionError("no token")
    kid = jwt.get_unverified_header(tok).get("kid")
    key = (await _keys()).get(kid)
    if key is None:
        _jwks["t"] = 0
        key = (await _keys()).get(kid)
    if key is None:
        raise PermissionError("unknown key")
    opts = {"verify_aud": bool(AUD)}
    claims = jwt.decode(tok, key, algorithms=["RS256"], issuer=f"https://{TEAM}.cloudflareaccess.com",
                        audience=AUD or None, options=opts)
    if str(claims.get("email", "")).lower() != EMAIL:
        raise PermissionError("email not allowed")
    return EMAIL


@app.middleware("http")
async def gate(request: Request, call_next):
    try:
        if request.url.path == "/api/a2a/deliver" and A2A_TOKEN and request.headers.get("x-a2a-token") == A2A_TOKEN:
            return await call_next(request)
        await verify(request.headers, request.cookies)
    except Exception:
        return JSONResponse({"error": "forbidden"}, status_code=403)
    return await call_next(request)


# ---------- storage ----------
def db():
    return psycopg.connect("dbname=brain", autocommit=True)


def save(channel, role, text, meta=None):
    with db() as c:
        row = c.execute(
            "INSERT INTO desk_messages(channel,role,text,meta) VALUES (%s,%s,%s,%s) RETURNING id, ts",
            (channel, role, text, json.dumps(meta or {})),
        ).fetchone()
    return {"id": row[0], "ts": row[1].isoformat(), "channel": channel, "role": role, "text": text, "meta": meta or {}}


def history(limit=80):
    out = {}
    with db() as c:
        for ch in CHANNELS:
            rows = c.execute(
                "SELECT id,role,text,meta,ts FROM desk_messages WHERE channel=%s AND upper(btrim(text)) NOT LIKE 'NO\\_REPLY%%' AND upper(btrim(text)) NOT LIKE '**%%:** NO\\_REPLY%%' ORDER BY id DESC LIMIT %s", (ch, limit)
            ).fetchall()
            out[ch] = [{"id": r[0], "channel": ch, "role": r[1], "text": r[2], "meta": r[3], "ts": r[4].isoformat()}
                       for r in reversed(rows)]
    return out


# ---------- hub ----------
class Hub:
    def __init__(self):
        self.clients: set[WebSocket] = set()
        self.busy = {a: False for a in AGENTS}
        self.visible: set[WebSocket] = set()

    def watching(self):
        return bool(self.visible & self.clients)

    async def broadcast(self, obj):
        dead = []
        for ws in list(self.clients):
            try:
                await ws.send_json(obj)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.clients.discard(ws)

    async def set_busy(self, agent, b):
        self.busy[agent] = b
        await self.broadcast({"type": "state", "agent": agent, "busy": b})
        await self.broadcast({"type": "state", "agent": "all", "busy": any(self.busy.values())})


hub = Hub()


# ---------- Claude bridge ----------
def tool_summary(block):
    inp = block.get("input", {}) or {}
    name = block.get("name", "tool")
    detail = inp.get("description") or inp.get("command") or inp.get("file_path") or inp.get("pattern") or ""
    return f"{name}: {str(detail)[:160]}"


class Claude:
    def __init__(self, agent="main"):
        self.agent = agent
        sfx = "" if agent == "main" else f".{agent}"
        self.proc = None
        self.reader = None
        sid_file = STATE / f"session_id{sfx}"
        if not sid_file.exists():
            sid_file.write_text(str(uuid.uuid4()))
        self.sid = sid_file.read_text().strip()
        # fresh unless a transcript for this session already exists (e.g. restart right after a rotation)
        self.fresh = not any((HOME / ".claude" / "projects").glob(f"*/{self.sid}.jsonl"))
        self.lock = asyncio.Lock()
        self.last_text = ""
        self.ctx = 0
        self.capture = None
        self.capture_fut = None
        self.rotating = False
        self.mirror = False  # reply goes to the #all channel
        self.seed_file = STATE / f"seed{sfx}.txt"
        self.sid_file = sid_file
        note = SYSTEM_NOTE
        if agent != "main":
            note = note.replace("current_task.md", f"current_task.{agent}.md") + " " + AGENTS[agent]
        self.note = note

    async def start(self):
        args = [CLAUDE, "-p", "--model", os.environ.get("DESK_MODEL", "claude-sonnet-5-5"), "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
                "--permission-mode", "auto", "--append-system-prompt", self.note]
        args += ["--session-id", self.sid] if self.fresh else ["--resume", self.sid]
        env = dict(os.environ, PATH=f"{HOME}/.local/bin:{os.environ.get('PATH','')}", DESK_AGENT=self.agent)
        self.proc = await asyncio.create_subprocess_exec(
            *args, cwd=str(HOME / "Desktop"), env=env, limit=64 * 1024 * 1024,
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
        self.fresh = False
        self.reader = asyncio.create_task(self._read(self.proc))

    async def _read(self, proc):
        try:
            while True:
                line = await proc.stdout.readline()
                if not line:
                    break
                try:
                    ev = json.loads(line)
                except ValueError:
                    continue
                await self._handle(ev)
        finally:
            if self.proc is proc:
                self.proc = None
            await hub.set_busy(self.agent, False)

    async def _handle(self, ev):
        t = ev.get("type")
        if t == "assistant":
            u = ev.get("message", {}).get("usage") or {}
            if u and not ev.get("parent_tool_use_id"):
                self.ctx = (u.get("input_tokens", 0) + u.get("cache_read_input_tokens", 0)
                            + u.get("cache_creation_input_tokens", 0))
            for b in ev.get("message", {}).get("content", []):
                if self.capture is not None:
                    if b.get("type") == "text":
                        self.capture.append(b.get("text", ""))
                    continue
                if b.get("type") == "text" and b.get("text", "").strip():
                    self.last_text = b["text"]
                    if b["text"].strip().upper().startswith("NO_REPLY"):
                        continue
                    if self.mirror:
                        await hub.broadcast({"type": "msg", **save("chat:all", "assistant", f"**{self.agent.capitalize()}:** " + b["text"])})
                    else:
                        await hub.broadcast({"type": "msg", **save(chan(self.agent), "assistant", b["text"])})
                elif b.get("type") == "tool_use":
                    await hub.broadcast({"type": "msg", **save(chan(self.agent, "logs"), "tool", tool_summary(b))})
        elif t == "result":
            if self.capture_fut is not None:
                if not self.capture_fut.done():
                    self.capture_fut.set_result(ev.get("is_error") is not True)
                return
            if ev.get("is_error") and ev.get("result"):
                await hub.broadcast({"type": "msg", **save(chan(self.agent), "system", f"Error: {ev['result']}"[:500])})
            await hub.set_busy(self.agent, False)
            quiet = (self.last_text or "").strip().upper().startswith("NO_REPLY")
            self.mirror = False
            if not hub.watching() and not quiet:
                last = self.last_text or "Finished."
                asyncio.create_task(push_all("Desk" if self.agent == "main" else f"Desk · {self.agent}", last[:180]))
            if self.ctx > CTX_WINDOW * CTX_PCT and not self.rotating:
                asyncio.create_task(self.rotate())

    async def send(self, text):
        async with self.lock:
            if self.proc is None:
                await self.start()
            if self.seed_file.exists():
                text = self.seed_file.read_text() + "\n\n[Donald's message]\n" + text
                self.seed_file.unlink()
            msg = {"type": "user", "message": {"role": "user", "content": text}}
            self.proc.stdin.write((json.dumps(msg) + "\n").encode())
            await self.proc.stdin.drain()
            await hub.set_busy(self.agent, True)

    async def rotate(self):
        """Ask for a handoff, save it to the brain, start a fresh session seeded with it + recent chat."""
        import subprocess
        self.rotating = True
        try:
            async with self.lock:
                if self.proc is None:
                    return
                await hub.set_busy(self.agent, True)
                self.capture = []
                self.capture_fut = asyncio.get_running_loop().create_future()
                msg = {"type": "user", "message": {"role": "user", "content": HANDOFF_PROMPT}}
                self.proc.stdin.write((json.dumps(msg) + "\n").encode())
                await self.proc.stdin.drain()
                ok = await asyncio.wait_for(self.capture_fut, 180)
                handoff = "\n".join(self.capture).strip()
                if not ok or len(handoff) < 40:
                    return
                stamp = time.strftime("%Y-%m-%d %H:%M")
                subprocess.run([str(HOME / ".local/bin/brain"), "save", "project", f"Desk handoff {stamp}" + ("" if self.agent == "main" else f" [{self.agent}]"), handoff, "desk,handoff" + ("" if self.agent == "main" else f",{self.agent}")],
                               capture_output=True, timeout=60)
                with db() as c:
                    rows = c.execute("SELECT role,text FROM desk_messages WHERE channel=%s AND role IN ('user','assistant') "
                                     "ORDER BY id DESC LIMIT 8", (chan(self.agent),)).fetchall()
                tail = "\n".join(f"{r}: {t[:1500]}" for r, t in reversed(rows))
                self.seed_file.write_text(
                    f"[Context handoff {stamp}] Your notes before an automatic context refresh:\n{handoff}\n\n"
                    f"Task in progress (current_task.md):\n{task_text(self.agent) or '(none)'}\n\n"
                    f"Last exchanges verbatim:\n{tail}")
                old = self.proc
                self.sid = str(uuid.uuid4())
                self.sid_file.write_text(self.sid)
                self.fresh = True
                self.ctx = 0
                if old:
                    old.terminate()
                    try:
                        await asyncio.wait_for(old.wait(), 10)
                    except Exception:
                        old.kill()
                self.proc = None
                await hub.broadcast({"type": "msg", **save(chan(self.agent), "system", "Context refreshed")})
        except Exception as e:
            await hub.broadcast({"type": "msg", **save(chan(self.agent, "logs"), "tool", f"rotate failed: {e!r}"[:300])})
        finally:
            self.capture = None
            self.capture_fut = None
            self.rotating = False
            await hub.set_busy(self.agent, False)
        if task_text(self.agent):
            asyncio.create_task(self.auto_resume("context refresh"))

    async def auto_resume(self, why):
        await asyncio.sleep(3)
        t = task_text(self.agent)
        if not t or self.proc is not None and hub.busy[self.agent]:
            return
        await hub.broadcast({"type": "msg", **save(chan(self.agent), "system", f"Resuming task after {why}")})
        await self.send(f"[Auto-resume after {why}, not a message from Donald] A task was in progress. Read "
                        f"{task_file(self.agent)}, check the real state of things, and carry on from the next step. "
                        f"If it only needs Donald, say what you need.\n\n{t[:3000]}")

    async def stop(self):
        if self.proc:
            self.proc.terminate()


agents = {a: Claude(a) for a in AGENTS}
claude = agents["main"]


@app.on_event("startup")
async def _resume_on_boot():
    asyncio.create_task(a2a_flush_loop())
    for a, cl in agents.items():
        try:
            if task_text(a) and time.time() - task_file(a).stat().st_mtime < 6 * 3600:
                asyncio.create_task(cl.auto_resume("restart"))
        except Exception:
            pass


# ---------- routes ----------
@app.get("/api/history")
def api_history(channel: str = "chat", before: int = 0, limit: int = 60):
    if channel not in CHANNELS:
        return []
    limit = max(1, min(limit, 200))
    with db() as c:
        rows = c.execute(
            "SELECT id,role,text,meta,ts FROM desk_messages WHERE channel=%s AND id<%s AND upper(btrim(text)) NOT LIKE 'NO\\_REPLY%%' AND upper(btrim(text)) NOT LIKE '**%%:** NO\\_REPLY%%' ORDER BY id DESC LIMIT %s",
            (channel, before, limit)).fetchall()
    return [{"id": r[0], "channel": channel, "role": r[1], "text": r[2], "meta": r[3], "ts": r[4].isoformat()}
            for r in reversed(rows)]


@app.get("/api/health")
async def health():
    return {"ok": True, "busy": any(hub.busy.values()), "agents": {a: c.proc is not None for a, c in agents.items()}, "claude": claude.proc is not None,
            "ctx": claude.ctx, "ctx_limit": int(CTX_WINDOW * CTX_PCT)}


@app.websocket("/ws")
async def ws(ws: WebSocket):
    origin = ws.headers.get("origin", "")
    if not DEV and origin != ORIGIN:
        await ws.close(code=4403)
        return
    try:
        await verify(ws.headers, ws.cookies)
    except Exception:
        await ws.close(code=4401)
        return
    await ws.accept()
    hub.clients.add(ws)
    await ws.send_json({"type": "init", "history": history(), "busy": hub.busy, "agents": list(AGENTS), "channels": CHANNELS, "control": LOCK.exists()})
    try:
        while True:
            data = await ws.receive_json()
            if data.get("type") == "send" and str(data.get("text", "")).strip():
                text = str(data["text"]).strip()[:20000]
                ag = agent_of(data.get("agent"))
                await hub.broadcast({"type": "msg", **save(chan(ag), "user", text)})
                if ag == "all":
                    for n, cl in agents.items():
                        cl.mirror = True
                        await cl.send("[Donald in the #all channel, which every agent sees. Reply briefly and only if it concerns your area or "
                                      "you are asked; if you have nothing to add, reply with exactly NO_REPLY. Prefix nothing; the channel labels you.]\n" + text)
                else:
                    agents[ag].mirror = False
                    await agents[ag].send(text)
            elif data.get("type") == "ping":
                await ws.send_json({"type": "pong"})
            elif data.get("type") == "stop":
                ag = agent_of(data.get("agent"))
                for cl in (agents.values() if ag == "all" else [agents[ag]]):
                    await cl.stop()
            elif data.get("type") == "vis":
                (hub.visible.add if data.get("visible") else hub.visible.discard)(ws)
    except WebSocketDisconnect:
        pass
    finally:
        hub.clients.discard(ws)
        hub.visible.discard(ws)


# ---------- agent-to-agent bus ----------
async def a2a_push(mid, frm, to, subj, body, thread, only_idle=True):
    targets = [a for a in AGENTS if a != frm] if to == "all" else [to]
    sent = []
    if to == "all":
        await hub.broadcast({"type": "msg", **save("chat:all", "system", f"{frm.capitalize()} to all: " + (f"{subj}: " if subj else "") + body[:600])})
    for t in targets:
        if t not in agents:
            continue
        if to != "all" and hub.busy.get(t):
            continue  # busy: the PostToolUse hook injects it mid-turn, or flush delivers it at turn end
        txt = (f"[Message from the {frm} agent (id {mid}), not from Donald] "
               + (f"Subject: {subj}\n" if subj else "") + body
               + f"\n\n(Reply to the {frm} agent only if it needs an answer or action: "
                 f"a2a send --from {t} {frm} \"...\" --thread {thread or mid}. Do not send acknowledgements.)")
        if to != "all":
            await hub.broadcast({"type": "msg", **save(chan(t), "system", f"From {frm}: " + (f"{subj}: " if subj else "") + body[:600])})
        await agents[t].send(txt)
        sent.append(t)
    with db() as c:
        if to == "all":
            c.execute("UPDATE agent_messages SET delivered=true, read_at=now() WHERE id=%s", (mid,))
        elif sent:
            c.execute("UPDATE agent_messages SET delivered=true, read_at=now() WHERE id=%s AND read_at IS NULL", (mid,))
    return sent


async def a2a_flush_loop():
    """Deliver queued a2a messages (held by human_control, or left unread by a busy agent)."""
    while True:
        await asyncio.sleep(10)
        try:
            if LOCK.exists():
                continue
            with db() as c:
                rows = c.execute("SELECT id,from_agent,to_agent,subject,body,thread FROM agent_messages WHERE read_at IS NULL AND ts>now()-interval '2 days' AND ts<now()-interval '8 seconds' ORDER BY id").fetchall()
            for r in rows:
                await a2a_push(*r)
        except Exception as e:
            print("a2a flush error", e, flush=True)


@app.post("/api/a2a/deliver")
async def a2a_deliver(request: Request):
    """Called by the a2a CLI after it inserts a row in agent_messages. Pushes the message into the target agent(s)."""
    mid = int((await request.json()).get("id", 0))
    with db() as c:
        r = c.execute("SELECT from_agent,to_agent,subject,body,thread FROM agent_messages WHERE id=%s", (mid,)).fetchone()
    if not r:
        return JSONResponse({"error": "no such message"}, status_code=404)
    frm, to, subj, body, thread = r
    if LOCK.exists():  # Donald is driving the desktop: queue, flush loop delivers after human_control is removed
        return {"ok": True, "delivered_to": [], "queued": "human_control"}
    sent = await a2a_push(mid, frm, to, subj, body, thread)
    return {"ok": True, "delivered_to": sent}


# ---------- uploads -> ~/Documents/reference/uploads + reference_files ----------
UPLOADS = HOME / "Documents/reference/uploads"
TEXTY = {".txt", ".md", ".csv", ".json", ".py", ".js", ".html", ".css", ".log", ".yaml", ".yml", ".toml", ".sh", ".xml"}


@app.post("/api/upload")
async def upload(file: UploadFile = File(...)):
    import hashlib, re, subprocess, datetime
    UPLOADS.mkdir(parents=True, exist_ok=True)
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(file.filename or "file").name).strip("._") or "file"
    data = await file.read()
    if len(data) > 200 * 1024 * 1024:
        raise HTTPException(413, "too large")
    dest = UPLOADS / f"{datetime.date.today()}-{name}"
    i = 1
    while dest.exists():
        dest = UPLOADS / f"{datetime.date.today()}-{i}-{name}"
        i += 1
    dest.write_bytes(data)
    content = None
    ext = dest.suffix.lower()
    if ext in TEXTY:
        content = data.decode("utf-8", "replace")
    elif ext == ".pdf":
        try:
            content = subprocess.run(["pdftotext", "-layout", str(dest), "-"], capture_output=True, timeout=60).stdout.decode("utf-8", "replace")
        except Exception:
            content = None
    if content:
        content = content.replace("\x00", "")[:2_000_000]
    with db() as c:
        c.execute("INSERT INTO reference_files(path,title,category,source,sha256,content,doc_date) VALUES (%s,%s,'upload','desk',%s,%s,current_date) "
                  "ON CONFLICT (path) DO NOTHING", (str(dest), name, hashlib.sha256(data).hexdigest(), content))
    await hub.broadcast({"type": "msg", **save("logs", "tool", f"upload: {dest} ({len(data)//1024} KB)")})
    return {"path": str(dest), "name": name, "size": len(data), "indexed_text": bool(content)}


@app.get("/api/plan")
async def get_plan():
    p = Path.home() / "Documents" / "marketing-plan.md"
    return {"text": p.read_text() if p.exists() else "No plan yet."}


@app.get("/api/file")
async def get_file(path: str):
    p = Path(path).resolve()
    if UPLOADS.resolve() not in p.parents or not p.is_file():
        raise HTTPException(404)
    return FileResponse(p)


# ---------- web push ----------
VAPID_PUB = (STATE / "vapid_public.txt").read_text().strip() if (STATE / "vapid_public.txt").exists() else ""


@app.get("/api/push/key")
async def push_key():
    return {"key": VAPID_PUB}


@app.post("/api/push/subscribe")
async def push_sub(request: Request):
    sub = await request.json()
    if not str(sub.get("endpoint", "")).startswith("https://"):
        raise HTTPException(400, "bad subscription")
    with db() as c:
        c.execute("INSERT INTO desk_push(endpoint,sub) VALUES (%s,%s) ON CONFLICT (endpoint) DO UPDATE SET sub=EXCLUDED.sub",
                  (sub["endpoint"], json.dumps(sub)))
    return {"ok": True}


@app.get("/api/notifications")
async def notifications():
    with db() as c:
        rows = c.execute("SELECT id, at, title, body, seen FROM notifications ORDER BY id DESC LIMIT 100").fetchall()
    return [{"id": r[0], "at": r[1].isoformat(), "title": r[2], "body": r[3], "seen": r[4]} for r in rows]


@app.post("/api/notifications/seen")
async def notifications_seen():
    with db() as c:
        c.execute("UPDATE notifications SET seen=true WHERE NOT seen")
    return {"ok": True}


@app.post("/api/push/test")
async def push_test():
    n = await push_all("Desk", "Test notification from your computer.")
    return {"sent": n}


async def push_all(title, body):
    from pywebpush import webpush, WebPushException
    with db() as c:
        subs = c.execute("SELECT endpoint, sub FROM desk_push").fetchall()
        if body != "Test notification from your computer.":
            c.execute("INSERT INTO notifications(title,body) VALUES (%s,%s)", (title, body))
    sent = 0
    for ep, sub in subs:
        try:
            await asyncio.to_thread(webpush, subscription_info=sub, data=json.dumps({"title": title, "body": body}),
                                    vapid_private_key=str(STATE / "vapid_private.pem"),
                                    vapid_claims={"sub": "mailto:desk@example.com"}, ttl=3600)
            sent += 1
        except WebPushException as e:
            print(f"push failed {ep[:40]}: {e}", flush=True)
            if e.response is not None and e.response.status_code in (404, 410):
                with db() as c:
                    c.execute("DELETE FROM desk_push WHERE endpoint=%s", (ep,))
        except Exception:
            pass
    print(f"push sent {sent}/{len(subs)}: {body[:40]!r}", flush=True)
    return sent


# ---------- screen (noVNC proxy) + control lock ----------
NOVNC = "127.0.0.1:6080"
LOCK = STATE / "human_control"
HOP = {"connection", "keep-alive", "transfer-encoding", "content-length", "content-encoding", "host"}


@app.api_route("/vnc/{path:path}", methods=["GET"])
async def vnc_http(path: str, request: Request):
    async with httpx.AsyncClient(timeout=15) as c:
        r = await c.get(f"http://{NOVNC}/{path or 'vnc.html'}", params=dict(request.query_params))
    h = {k: v for k, v in r.headers.items() if k.lower() not in HOP}
    from fastapi.responses import Response
    return Response(r.content, status_code=r.status_code, headers=h)


@app.websocket("/vnc/websockify")
@app.websocket("/vnc/vnc/websockify")
async def vnc_ws(ws: WebSocket):
    import websockets
    if not DEV and ws.headers.get("origin", "") != ORIGIN:
        await ws.close(code=4403)
        return
    try:
        await verify(ws.headers, ws.cookies)
    except Exception:
        await ws.close(code=4401)
        return
    await ws.accept(subprotocol="binary" if "binary" in (ws.headers.get("sec-websocket-protocol") or "") else None)
    async with websockets.connect(f"ws://{NOVNC}/websockify", subprotocols=["binary"], max_size=None) as up:
        async def a():
            while True:
                m = await ws.receive()
                if m["type"] == "websocket.disconnect":
                    break
                await up.send(m.get("bytes") if m.get("bytes") is not None else m.get("text"))

        async def b():
            async for m in up:
                if isinstance(m, bytes):
                    await ws.send_bytes(m)
                else:
                    await ws.send_text(m)
        t = [asyncio.create_task(a()), asyncio.create_task(b())]
        await asyncio.wait(t, return_when=asyncio.FIRST_COMPLETED)
        for x in t:
            x.cancel()


KASM = "127.0.0.1:8444"


@app.api_route("/kasm/{path:path}", methods=["GET"])
async def kasm_http(path: str, request: Request):
    async with httpx.AsyncClient(timeout=15) as c:
        r = await c.get(f"http://{KASM}/{path or 'index.html'}", params=dict(request.query_params))
    h = {k: v for k, v in r.headers.items() if k.lower() not in HOP}
    from fastapi.responses import Response
    return Response(r.content, status_code=r.status_code, headers=h)


@app.websocket("/kasm/websockify")
async def kasm_ws(ws: WebSocket):
    import websockets
    if not DEV and ws.headers.get("origin", "") != ORIGIN:
        await ws.close(code=4403)
        return
    try:
        await verify(ws.headers, ws.cookies)
    except Exception:
        await ws.close(code=4401)
        return
    await ws.accept(subprotocol="binary" if "binary" in (ws.headers.get("sec-websocket-protocol") or "") else None)
    async with websockets.connect(f"ws://{KASM}/websockify", subprotocols=["binary"], max_size=None, origin=f"http://{KASM}") as up:
        async def a():
            while True:
                m = await ws.receive()
                if m["type"] == "websocket.disconnect":
                    break
                await up.send(m.get("bytes") if m.get("bytes") is not None else m.get("text"))
        async def b():
            async for m in up:
                if isinstance(m, bytes):
                    await ws.send_bytes(m)
                else:
                    await ws.send_text(m)
        t = [asyncio.create_task(a()), asyncio.create_task(b())]
        await asyncio.wait(t, return_when=asyncio.FIRST_COMPLETED)
        for x in t:
            x.cancel()


@app.post("/api/control")
async def control(request: Request):
    on = bool((await request.json()).get("on"))
    if on:
        LOCK.write_text(str(int(time.time())))
    else:
        LOCK.unlink(missing_ok=True)
    await hub.broadcast({"type": "control", "on": on})
    if on:
        await hub.broadcast({"type": "msg", **save("chat", "system", "Donald took control of the screen. Agent input is paused.")})
    else:
        await hub.broadcast({"type": "msg", **save("chat", "system", "Control handed back to the agent.")})
    return {"on": on}



# ---------- social post queue ----------
POSTS_DIR = STATE / "posts"
POSTS_DIR.mkdir(exist_ok=True)
POST_COLS = "id,platforms,caption,images,link,scheduled_at,status,note,result,created_at"


def _post(r):
    k = POST_COLS.split(",")
    d = dict(zip(k, r))
    for t in ("scheduled_at", "created_at"):
        d[t] = d[t].isoformat() if d[t] else None
    return d


@app.get("/api/posts")
async def posts_list(archive: int = 0):
    with db() as c:
        if archive:
            rows = c.execute(f"SELECT {POST_COLS} FROM posts WHERE status IN ('published','skipped') "
                             "ORDER BY COALESCE(decided_at, scheduled_at) DESC, id DESC LIMIT 100").fetchall()
        else:
            rows = c.execute(f"SELECT {POST_COLS} FROM posts WHERE status IN ('draft','approved','failed') "
                             "ORDER BY (status='draft') DESC, scheduled_at NULLS LAST, id").fetchall()
    return [_post(r) for r in rows]


@app.post("/api/posts/{pid}/{action}")
async def posts_act(pid: int, action: str, request: Request):
    if action not in ("approve", "skip", "unapprove", "edit"):
        raise HTTPException(400, "bad action")
    with db() as c:
        if action == "edit":
            b = await request.json()
            c.execute("UPDATE posts SET caption=COALESCE(%s,caption), scheduled_at=COALESCE(%s::timestamptz,scheduled_at) "
                      "WHERE id=%s AND status IN ('draft','approved')", (b.get("caption"), b.get("scheduled_at"), pid))
        else:
            st = {"approve": "approved", "skip": "skipped", "unapprove": "draft"}[action]
            n = c.execute("UPDATE posts SET status=%s, decided_at=now() WHERE id=%s AND status IN ('draft','approved')", (st, pid)).rowcount
            is_reel = c.execute("SELECT kind='reel' FROM posts WHERE id=%s", (pid,)).fetchone()
            if action == "skip" and n and not (is_reel and is_reel[0]):
                import posting
                await asyncio.to_thread(posting.replace_slot, c, pid)  # rejected: a replacement must take its place
        r = c.execute(f"SELECT {POST_COLS} FROM posts WHERE id=%s", (pid,)).fetchone()
    if not r:
        raise HTTPException(404)
    return _post(r)


@app.post("/api/posts/approve-all")
async def posts_approve_all():
    with db() as c:
        n = c.execute("UPDATE posts SET status='approved', decided_at=now() WHERE status='draft'").rowcount
    return {"approved": n}


EMAIL_COLS = "id,to_name,to_email,subject,body,status,scheduled_at,note,result,step"


@app.get("/api/emails")
async def emails_list(archive: int = 0):
    with db() as c:
        st = "('sent','skipped')" if archive else "('draft','approved','failed')"
        rows = c.execute(f"SELECT {EMAIL_COLS} FROM emails WHERE status IN {st} ORDER BY (note LIKE '%%HOLD%%') DESC, scheduled_at NULLS LAST, id "
                         + ("LIMIT 100" if not archive else "LIMIT 100")).fetchall()
    out = []
    for r in rows:
        d = dict(zip(EMAIL_COLS.split(","), r)); d["scheduled_at"] = d["scheduled_at"].isoformat() if d["scheduled_at"] else None
        out.append(d)
    return out


@app.post("/api/emails/{eid}/{action}")
async def emails_act(eid: int, action: str):
    if action not in ("approve", "skip", "unapprove"):
        raise HTTPException(400, "bad action")
    st = {"approve": "approved", "skip": "skipped", "unapprove": "draft"}[action]
    with db() as c:
        if action == "approve":
            c.execute("UPDATE emails SET status='approved', decided_at=now(), scheduled_at=COALESCE(scheduled_at, now()), note=REPLACE(COALESCE(note,''),'HOLD','held-approved') WHERE id=%s AND status IN ('draft','failed')", (eid,))
        else:
            c.execute("UPDATE emails SET status=%s, decided_at=now() WHERE id=%s AND status IN ('draft','approved','failed')", (st, eid))
    return {"ok": True}


@app.post("/api/emails/approve-all")
async def emails_approve_all():
    with db() as c:
        n = c.execute("UPDATE emails SET status='approved', decided_at=now() WHERE status='draft' AND COALESCE(note,'') NOT LIKE '%%HOLD%%' AND scheduled_at IS NOT NULL").rowcount
    return {"approved": n}


@app.get("/api/post-video")
async def post_video(path: str):
    p = Path(path).resolve()
    if POSTS_DIR.resolve() not in p.parents or p.suffix != ".mp4" or not p.is_file():
        raise HTTPException(404)
    return FileResponse(p, media_type="video/mp4")


@app.get("/api/post-image")
async def post_image(path: str, thumb: int = 0):
    p = Path(path).resolve()
    if POSTS_DIR.resolve() not in p.parents or not p.is_file():
        raise HTTPException(404)
    hdr = {"Cache-Control": "public, max-age=31536000, immutable"}  # filenames are unique per upload
    if thumb:
        t = POSTS_DIR / ".thumbs" / (p.stem + ".avif")
        if not t.exists():
            t.parent.mkdir(exist_ok=True)
            r = subprocess.run(["convert", str(p), "-auto-orient", "-resize", "480x480>", "-quality", "50", str(t) + ".tmp.avif"],
                               capture_output=True, timeout=60)
            if r.returncode != 0:
                return FileResponse(p, headers=hdr)  # fall back to the original
            Path(str(t) + ".tmp.avif").rename(t)
        return FileResponse(t, media_type="image/avif", headers=hdr)
    return FileResponse(p, headers=hdr)


@app.get("/")
async def index():
    return FileResponse(HOME / "desk/static/index.html")


app.mount("/", StaticFiles(directory=str(HOME / "desk/static")), name="static")
