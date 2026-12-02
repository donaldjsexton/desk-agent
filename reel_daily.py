"""Daily noon Reel (Donald 2026-11-25): builds a Reel from the gallery post scheduled for this evening, posts to FB + IG.
Run by desk-reel.timer at 12:00 ET. usage: reel_daily.py [post_id] [--dry]"""
import sys, subprocess, random, shutil, uuid, json, datetime as dt, pathlib
import psycopg
import posting

HOME = pathlib.Path.home() / "desk"
PUB = HOME / "state" / "public"
OUT = HOME / "state" / "out" / "reel_daily"
MUSIC = HOME / "state" / "out" / "reel" / "music"
OUT.mkdir(parents=True, exist_ok=True)
args = [a for a in sys.argv[1:] if not a.startswith("--")]




def build(imgs, out):
    n = len(imgs); d = 2.0; x = 0.4
    cmd = ["ffmpeg", "-y", "-loglevel", "error"]
    f = []
    for i, p in enumerate(imgs):
        cmd += ["-loop", "1", "-t", str(d + x), "-i", p]
        f.append(f"[{i}:v]split[a{i}][b{i}];[a{i}]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=30:5[bg{i}];"
                 f"[b{i}]scale=1080:1920:force_original_aspect_ratio=decrease[fg{i}];[bg{i}][fg{i}]overlay=(W-w)/2:(H-h)/2,setsar=1,fps=30,format=yuv420p[v{i}]")
    last = "v0"; off = d
    for i in range(1, n):
        f.append(f"[{last}][v{i}]xfade=transition=fade:duration={x}:offset={off:.2f}[x{i}]"); last = f"x{i}"; off += d
    total = d * n + x
    song = random.choice(sorted(MUSIC.glob("*.mp3")))
    cmd += ["-i", str(song)]
    f.append(f"[{n}:a]atrim=0:{total:.2f},afade=t=in:d=0.5,afade=t=out:st={total-1.5:.2f}:d=1.5,volume=0.8[aud]")
    cmd += ["-filter_complex", ";".join(f), "-map", f"[{last}]", "-map", "[aud]", "-t", f"{total:.2f}",
            "-pix_fmt", "yuv420p", "-profile:v", "high", "-c:v", "libx264", "-preset", "fast", "-crf", "20", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(out)]
    subprocess.run(cmd, check=True)


POSTS = HOME / "state" / "posts"

def prepare(c, day):
    """Build the Reels for `day` and queue them as drafts (kind='reel') with a preview. Gallery -> 12:00, minis -> 15:00."""
    lo = dt.datetime.combine(day, dt.time(0), posting.TZ); hi = lo + dt.timedelta(days=1)
    rows = c.execute("""select id,caption,images,note from posts where scheduled_at>=%s and scheduled_at<%s and kind='story'
        and status in ('draft','approved') order by scheduled_at""", (lo, hi)).fetchall()
    made = []
    for pid, caption, images, note in rows:
        if c.execute("select 1 from posts where kind='reel' and note like %s and status<>'skipped'", (f"%[reel-for:{pid}]%",)).fetchone():
            continue
        note = note or ""
        imgs = [i for i in images if pathlib.Path(i).exists()]
        minis = "minis" in note.lower() or "[ad]" in note.lower()
        at = dt.datetime.combine(day, dt.time(15 if minis else 12), posting.TZ)
        if len(imgs) >= 8 and "[ad]" not in note.lower():
            out = POSTS / f"reel-{pid}-{uuid.uuid4().hex[:6]}.mp4"
            build(imgs[:8], out)
            first = caption.strip().split("\n")[0]
            if minis:
                cap = caption.strip()
            else:
                cap = f"{first}\n\nFull gallery posts tonight at 6 pm. Book your session: donaldsextonphotography.com/inquire\n\n#TampaBayPhotographer #ClearwaterPhotographer #FloridaWedding #FloridaWeddingPhotographer"
            poster = imgs[0]
        elif minis:
            out = POSTS / f"reel-{pid}-{uuid.uuid4().hex[:6]}.mp4"
            shutil.copy(HOME / "state/out/reel/reel2_music.mp4", out)
            cap = caption.strip(); poster = images[0]
        else:
            continue
        new = c.execute("insert into posts(platforms,caption,images,link,scheduled_at,note,kind) values (%s,%s,%s,%s,%s,%s,'reel') returning id",
                        (["reel"], cap, [poster], str(out), at, f"[reel] [reel-for:{pid}] Reel for post {pid}")).fetchone()[0]
        made.append(new)
    return made

if __name__ == "__main__":
    day = dt.datetime.now(posting.TZ).date() + dt.timedelta(days=1)
    if args:
        day = dt.date.fromisoformat(args[0])
    with posting.db() as c:
        print("queued reel drafts:", prepare(c, day))
