#!/usr/bin/env python3
"""
Comment-to-DM for @novabeautyclinic.london, run by GitHub every 15 minutes.

Built 8 Dec 2026 from dana-autopilot's dm_reply.py, because Blotato only
answers the comments Instagram pushes to it, and Instagram does not push every
one: two «بوستر» comments on 7 Dec never reached Blotato and got nothing.
This job reads the comments itself, so nothing is missed.

For every post in rules.json it reads the comments, and for every comment with
the post's word that nobody has answered yet it sends:
  1. a private reply: one line and a «دریافت فایل» button,
  2. a short public reply under the comment.
The tap goes to the Cloudflare Worker in worker/, which checks the follow, asks
them to follow if needed, then sends the plan with its link buttons.

A comment that already has a reply from the page (Blotato got it, or Ehsan
answered by hand) is left alone, so nobody gets the plan twice.

Safety:
  * config.json dm.mode must be "live" to send. "dry_run" only logs.
  * Comments older than dm.start_at, or older than 7 days, are never touched.
  * One DM per comment and one per person per post (state/dm_sent.json).

Exit codes: 0 fine, 1 sends failed, 2 the Instagram connection is broken.
Env: IG_ACCESS_TOKEN (required), DM_MODE overrides config.
"""
import json, os, random, re, sys, time, unicodedata
import urllib.parse, urllib.request, urllib.error
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG = os.path.join(ROOT, "config.json")
RULES = os.path.join(ROOT, "rules.json")
STATE = os.path.join(ROOT, "state", "dm_sent.json")

WINDOW_DAYS = 7          # Instagram allows a private reply within 7 days of the comment
MAX_SENDS = 120
SEND_GAP_S = 3
MAX_ERROR_STREAK = 3
MAX_TRIES = 4


class IGError(RuntimeError):
    pass


# ------------------------------------------------------------------ text (same rules as Dana)

_TRANS = str.maketrans({"ي": "ی", "ى": "ی", "ك": "ک", "ة": "ه", "ۀ": "ه", "أ": "ا", "إ": "ا", "آ": "ا"})
_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def norm(s):
    s = unicodedata.normalize("NFKC", s or "").translate(_TRANS).lower()
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    return re.sub(r"[\s‌‍ـ]+", "", s)


def tokens(s):
    s = unicodedata.normalize("NFKC", s or "").translate(_DIGITS)
    return {norm(w) for w in re.split(r"[^\w]+|_", s) if norm(w)}


def edit_distance(a, b):
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def hit(text, t, words, k):
    """Short keywords (3 letters or fewer, like «بو») must be a whole word.
    Longer ones match anywhere, and a short comment one or two letters off
    still matches, so typos get the plan."""
    nk = norm(k).translate(_DIGITS)
    if not nk:
        return False
    if len(nk) <= 3:
        return nk in words
    if nk in t:
        return True
    if len(t) <= len(nk) + 3:
        return edit_distance(t, nk) <= (1 if len(nk) <= 4 else 2)
    return False


def matches(text, keywords, exclude):
    t, words = norm(text), tokens(text)
    if any(hit(text, t, words, x) for x in exclude):
        return False
    return any(hit(text, t, words, k) for k in keywords)


# ------------------------------------------------------------------ io

def load(path, default=None):
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, path)


def ts(s):
    return datetime.strptime(s.replace("Z", "+0000"), "%Y-%m-%dT%H:%M:%S%z")


def code_of(permalink):
    m = re.search(r"/(?:reel|p|tv)/([^/?#]+)", permalink or "")
    return m.group(1) if m else ""


def asked_word(caption):
    """The word a caption asks for: «X» in a caption that says کامنت کن."""
    if "کامنت" not in (caption or ""):
        return ""
    m = re.search(r"«([^»]{1,30})»", caption)
    return norm(m.group(1)) if m else ""


# ------------------------------------------------------------------ api

class IG:
    def __init__(self, token, version):
        self.token = token
        self.base = f"https://graph.instagram.com/{version}"

    def _call(self, method, path, params=None, body=None):
        if path.startswith("http"):
            url = path
        else:
            params = dict(params or {}, access_token=self.token)
            url = f"{self.base}{path}?{urllib.parse.urlencode(params)}"
        data, headers = None, {}
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        elif method == "POST":
            data = b""
        req = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            raise IGError(f"{method} {path[:60]} -> HTTP {e.code}: {e.read().decode(errors='replace')[:400]}") from None
        except urllib.error.URLError as e:
            raise IGError(f"{method} {path[:60]} -> {e.reason}") from None

    def me(self):
        return self._call("GET", "/me", {"fields": "user_id,username"})

    def media(self, limit=200):
        out = []
        r = self._call("GET", "/me/media", {"fields": "id,caption,timestamp,permalink", "limit": 100})
        while True:
            out += r.get("data", [])
            nxt = r.get("paging", {}).get("next")
            if not nxt or len(out) >= limit:
                return out
            r = self._call("GET", nxt)

    def comments(self, media_id):
        out = []
        r = self._call("GET", f"/{media_id}/comments",
                       {"fields": "id,text,timestamp,from,username,replies{username,from}", "limit": 50})
        while True:
            out += r.get("data", [])
            nxt = r.get("paging", {}).get("next")
            if not nxt or len(out) > 5000:
                return out
            r = self._call("GET", nxt)

    def opening_dm(self, comment_id, text, button, rid):
        return self._call("POST", "/me/messages", body={"recipient": {"comment_id": comment_id}, "message": {
            "attachment": {"type": "template", "payload": {"template_type": "button", "text": text,
                "buttons": [{"type": "postback", "title": button, "payload": f"NOVA:SEND:{rid}"}]}}}})

    def public_reply(self, comment_id, text):
        return self._call("POST", f"/{comment_id}/replies", {"message": text})


# ------------------------------------------------------------------ main

def answered_by_us(c, own):
    for r in (c.get("replies") or {}).get("data", []):
        if r.get("username") in own or str((r.get("from") or {}).get("id", "")) in own:
            return True
    return False


def run(ig, cfg, rules, state, now, log=print):
    dmcfg = cfg.get("dm", {})
    mode = os.environ.get("DM_MODE") or dmcfg.get("mode", "dry_run")
    start_at = ts(dmcfg["start_at"]) if dmcfg.get("start_at") else now
    window_start = max(start_at, now - timedelta(days=WINDOW_DAYS))
    by_code = {p["code"]: p for p in rules["posts"] if p.get("code")}
    by_word = {norm(p["word"]): p for p in rules["posts"] if p.get("word")}
    exclude = rules.get("exclude", [])

    try:
        who = ig.me()
    except IGError as e:
        log(f"CONNECTION BROKEN: {e}")
        return 2
    own = {str(who.get("user_id", "")), who.get("username", "")}
    log(f"connected to @{who.get('username')} · mode={mode} · comments after {window_start.isoformat()}")

    sends = errors = skipped = streak = 0
    for m in ig.media():
        if ts(m["timestamp"]) < now - timedelta(days=30):
            continue
        post = by_code.get(code_of(m.get("permalink"))) or by_word.get(asked_word(m.get("caption")))
        if not post:
            if asked_word(m.get("caption")):
                log(f"NO RULE for a post that asks for a word: {m.get('permalink')} «{asked_word(m.get('caption'))}»")
            continue
        rid = post["id"]
        try:
            comments = ig.comments(m["id"])
        except IGError as e:
            errors += 1
            log(f"READ FAILED {rid}: {e}")
            continue
        done = state.setdefault(m["id"], {})
        users_done = {v.get("user") for v in done.values() if "failed" not in v}
        log(f"{rid}: {len(comments)} comments")
        for c in sorted(comments, key=lambda c: c.get("timestamp", "")):
            if c["id"] in done or ts(c["timestamp"]) < window_start:
                continue
            frm = c.get("from") or {}
            user = frm.get("username") or c.get("username", "")
            if str(frm.get("id", "")) in own or user in own:
                continue
            if not matches(c.get("text", ""), post["keywords"], exclude):
                continue
            if answered_by_us(c, own) or user in users_done:
                if mode == "live":
                    done[c["id"]] = {"user": user, "at": now.isoformat(), "skipped": "already answered"}
                skipped += 1
                continue
            if mode != "live":
                log(f"[dry run] {rid}: would DM @{user} for «{c.get('text', '')[:30]}»")
                continue
            if sends >= MAX_SENDS or streak >= MAX_ERROR_STREAK:
                log("stopping sends for this run, the rest go next run")
                break
            try:
                ig.opening_dm(c["id"], rules["opening"], rules["opening_button"], rid)
            except IGError as e:
                errors += 1
                streak += 1
                tries = state.setdefault("_tries", {})
                tries[c["id"]] = tries.get(c["id"], 0) + 1
                log(f"DM FAILED {rid} @{user}: {e}")
                if tries[c["id"]] >= MAX_TRIES:
                    done[c["id"]] = {"user": user, "at": now.isoformat(), "failed": str(e)[:200]}
                time.sleep(SEND_GAP_S * 3)
                continue
            streak = 0
            sends += 1
            done[c["id"]] = {"user": user, "at": now.isoformat(), "c_at": c.get("timestamp", "")}
            users_done.add(user)
            log(f"DM sent {rid} @{user}")
            try:
                ig.public_reply(c["id"], random.choice(rules["replies"]))
            except IGError as e:
                done[c["id"]]["public_failed"] = str(e)[:200]
                log(f"public reply failed {rid} @{user}: {e}")
            time.sleep(SEND_GAP_S)
        if sends >= MAX_SENDS:
            break
    state["_report"] = {"at": now.isoformat(), "mode": mode, "sent": sends, "failed": errors, "skipped": skipped}
    log(f"done: {sends} sent, {errors} failed, {skipped} already answered")
    return 1 if (errors and not sends) else 0


def main():
    token = os.environ.get("IG_ACCESS_TOKEN")
    if not token:
        print("IG_ACCESS_TOKEN is not set")
        return 2
    cfg, rules = load(CONFIG), load(RULES)
    state = load(STATE, {})
    rc = run(IG(token, cfg.get("api_version", "v25.0")), cfg, rules, state, datetime.now(timezone.utc))
    save(STATE, state)
    return rc


if __name__ == "__main__":
    sys.exit(main())
