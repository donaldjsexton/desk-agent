# desk-agent

A personal "agent desk": a phone-friendly PWA that relays chat to a long-lived headless
[Claude Code](https://claude.com/claude-code) session, plus the scheduled routines that run
a small photography business around it (posting, inbox triage, analytics, backups).

Built and run by Donald Sexton on a single Linux machine. This repo is a sanitized export:
client data, credentials and server addresses are not included, and some paths and
hostnames are placeholders (`prod` is an SSH alias for the production host).

![Desk PWA: chat, posts, emails, plan and alerts tabs (sample data)](docs/screenshot.png)

*The PWA on a sample conversation. Real client data is never used in screenshots.*

## What's in it

| Path | What it does |
|---|---|
| `app.py` | FastAPI server: WebSocket chat relay to Claude Code, channels, uploads, push notifications. Every request must carry a valid Cloudflare Access JWT, since the tunnel always arrives from loopback. |
| `static/` | The PWA (vanilla JS, service worker, manifest). |
| `posting.py`, `post_reel.py`, `reel_daily.py` | Scheduled posting to Facebook, Instagram and the website, with an approval queue. |
| `emailer.py`, `reply_tracker.py`, `inbox_watch.py` | Capped, templated outreach via the Gmail API; reply flagging; inbox triage that never deletes. |
| `heartbeat.py`, `watchdog.py`, `morning_digest.py` | Health checks (tokens, backups, services) and a daily summary push. |
| `weekly_kpi.py`, `gsc_weekly.py` | Weekly site and Search Console reports. |
| `*_routine.sh` | Headless agent routines (photo, dev, research) run on a schedule. |
| `scripts/` | Maintenance and backup helpers. |

## Design notes

- **Human in the loop.** Anything outward-facing (publishing, sending, spending) goes through an
  approval queue or a standing, written permission with caps (for example, max emails per day).
- **Gated access.** The server never trusts source IP; it verifies the Cloudflare Access JWT.
- **Fail loud.** Heartbeat and watchdog push an alert when a token expires or a backup goes stale.
- **Shared memory.** Agents coordinate through a Postgres-backed memory and a small message bus.

## Status

Personal project, in daily use. Not packaged for reuse; read it as a worked example of running
agents with guardrails.
