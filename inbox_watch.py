"""Inbox watch (Donald 2026-11-28). Every 2h: (1) new 'left a review' emails from Google Business Profile -> Desk notification
(+ label 'Desk/Review'); (2) Google Voice texts that look like cold sales pitches -> label 'Desk/Cold pitch'. Labels only,
never archives or deletes. Real-looking texts are left alone. Accounts come from the google-agent token dir. State: state/inbox_watch.json."""
import json, re, subprocess, pathlib, urllib.parse as up, base64
import posting
ACCTS = sorted(p.stem for p in (pathlib.Path.home() / ".config/google-agent/tokens").glob("*.json"))
ST = pathlib.Path.home() / "desk/state/inbox_watch.json"
state = json.loads(ST.read_text()) if ST.exists() else {"seen": [], "reviews": []}
PITCH = re.compile(r"(?i)\b(i build websites|build websites|web ?design|website (?:for|redesign)|seo\b|rank(?:ing)? (?:higher|#1|on google)|more (?:leads|customers|clients)|"
                   r"marketing (?:agency|services)|ai assistant|voice ?os|show you (?:one|a (?:site|website|mockup))|finishing for a client|built before you pay|"
                   r"free (?:audit|mockup|demo)|grow your (?:business|bookings))")
G = "https://gmail.googleapis.com/gmail/v1/users/me/"
def api(a, url, method=None, body=None):
    cmd = ["google-agent", "api", a, url] + (["-X", method] if method else []) + (["-d", json.dumps(body)] if body else [])
    r = subprocess.run(cmd, capture_output=True, text=True).stdout.strip()
    try: return json.loads(r) if r else {}
    except Exception: return {}
def label_id(a, name):
    for l in api(a, G + "labels").get("labels", []):
        if l["name"] == name: return l["id"]
    return api(a, G + "labels", "POST", {"name": name, "labelListVisibility": "labelShow", "messageListVisibility": "show"}).get("id")
def body_text(p):
    out = ""
    if p.get("body", {}).get("data"): out += base64.urlsafe_b64decode(p["body"]["data"] + "==").decode("utf8", "ignore")
    for s in p.get("parts", []) or []: out += body_text(s)
    return out
new = []
for a in ACCTS:
    q = '(from:businessprofile-noreply@google.com subject:"left a review") OR from:txt.voice.google.com'
    for m in api(a, G + "messages?maxResults=30&q=" + up.quote(q + " newer_than:3d")).get("messages", []):
        key = a + ":" + m["id"]
        if key in state["seen"]: continue
        d = api(a, G + f"messages/{m['id']}?format=full")
        if not d: continue
        h = {x["name"]: x["value"] for x in d["payload"]["headers"]}
        subj, frm = h.get("Subject", ""), h.get("From", "")
        state["seen"].append(key)
        lid = None
        if "businessprofile-noreply" in frm and "left a review" in subj:
            if subj not in state["reviews"]:
                state["reviews"].append(subj); new.append(subj)
                posting.notify("New Google review", subj + " - reply is waiting in Business Profile", key="rev:" + subj, hours=72)
            lid = label_id(a, "Desk/Review")
        elif "txt.voice.google.com" in frm:
            if PITCH.search(d.get("snippet", "") + " " + body_text(d["payload"])): lid = label_id(a, "Desk/Cold pitch")
        if lid: api(a, G + f"messages/{m['id']}/modify", "POST", {"addLabelIds": [lid]})
state["seen"] = state["seen"][-500:]; state["reviews"] = state["reviews"][-200:]
ST.write_text(json.dumps(state))
print("accounts:", len(ACCTS), "new reviews:", new)
