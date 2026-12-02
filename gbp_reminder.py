"""Daily 10:30 ET: if a GBP post (platforms has gbp) is due today, push a reminder to publish it by hand (GBP posts API unavailable)."""
import datetime as dt, psycopg, posting
with posting.db() as c:
    lo = dt.datetime.combine(dt.datetime.now(posting.TZ).date(), dt.time(0), posting.TZ); hi = lo + dt.timedelta(days=1)
    for pid, cap in c.execute("select id, caption from posts where 'gbp'=any(platforms) and scheduled_at>=%s and scheduled_at<%s and status in ('draft','approved')", (lo, hi)).fetchall():
        posting.notify("GBP post due at 11 AM", f"Post {pid}: {cap[:80]}... Publish by hand in Business Profile.", key=f"gbp:{pid}", hours=20)
        print("reminded", pid)
