"""Post a Reel to FB Page + Instagram. usage: post_reel.py <public_filename> <caption_file> [fb] [ig]"""
import sys, json, time, requests
import posting
GRAPH = posting.GRAPH
name, capf = sys.argv[1], sys.argv[2]
which = sys.argv[3:] or ["fb", "ig"]
cap = open(capf).read().strip()
url = f"https://media.tampaforge.dev/{name}"
m = posting.meta()
out = {}
if "fb" in which:
    tok, pid = m["page_token"], m["page_id"]
    s = requests.post(f"{GRAPH}/{pid}/video_reels", data={"upload_phase": "start", "access_token": tok}, timeout=60).json()
    print("fb start", json.dumps(s)[:200])
    vid = s["video_id"]
    u = requests.post(s["upload_url"], headers={"Authorization": f"OAuth {tok}", "file_url": url}, timeout=300).json()
    print("fb upload", json.dumps(u)[:200])
    f = requests.post(f"{GRAPH}/{pid}/video_reels", data={"upload_phase": "finish", "video_id": vid, "video_state": "PUBLISHED",
                      "description": cap, "access_token": tok}, timeout=120).json()
    print("fb finish", json.dumps(f)[:300])
    out["fb"] = vid
    for _ in range(40):
        st = requests.get(f"{GRAPH}/{vid}", params={"fields": "status", "access_token": tok}, timeout=30).json()
        v = st.get("status", {}).get("video_status")
        if v in ("ready", "error"):
            print("fb status", json.dumps(st)[:300]); break
        time.sleep(6)
if "ig" in which:
    ig, tok = m["ig_user_id"], m["ig_token"]
    c = requests.post(f"{GRAPH}/{ig}/media", data={"media_type": "REELS", "video_url": url, "caption": cap, "share_to_feed": "true", "access_token": tok}, timeout=120).json()
    print("ig container", json.dumps(c)[:200])
    cid = c["id"]
    for _ in range(60):
        st = requests.get(f"{GRAPH}/{cid}", params={"fields": "status_code,status", "access_token": tok}, timeout=30).json()
        if st.get("status_code") in ("FINISHED", "ERROR", "EXPIRED"):
            print("ig status", json.dumps(st)[:300]); break
        time.sleep(6)
    if st.get("status_code") == "FINISHED":
        p = requests.post(f"{GRAPH}/{ig}/media_publish", data={"creation_id": cid, "access_token": tok}, timeout=60).json()
        print("ig publish", json.dumps(p)[:200]); out["ig"] = p.get("id")
print(json.dumps(out))
