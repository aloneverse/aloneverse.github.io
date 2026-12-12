#!/usr/bin/env python3
"""Sync photo posts from a PUBLIC Telegram channel into the website.

Reads https://t.me/s/<channel>, downloads new photos into tg/, and writes
data/posts.json. The website (index.html) reads that file and shows the
new drawings in the gallery. Only Python's standard library is used.

Caption format on Telegram:
    line 1 = title        (e.g. Tanjiro)
    line 2 = medium       (e.g. Pencil on paper)
"""
import html
import json
import os
import re
import sys
import urllib.request

CHANNEL = os.environ.get("TG_CHANNEL", "aloneverse_art")
BACKFILL = os.environ.get("BACKFILL", "false").strip().lower() == "true"
DATA = "data/posts.json"
IMG_DIR = "tg"
UA = "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 Chrome/120 Mobile Safari/537.36"


def get(url, binary=False):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        data = r.read()
    return data if binary else data.decode("utf-8", "replace")


def clean_caption(raw):
    raw = re.sub(r"<br\s*/?>", "\n", raw)
    raw = re.sub(r"<[^>]+>", "", raw)
    lines = [l.strip() for l in html.unescape(raw).split("\n")]
    return [l for l in lines if l]


def parse(page):
    """Return a list of messages (ascending id) that contain photos."""
    out = []
    chunks = page.split('data-post="')[1:]
    for ch in chunks:
        m = re.match(r"([^/\"]+)/(\d+)\"", ch)
        if not m:
            continue
        mid = int(m.group(2))
        photos = re.findall(
            r"tgme_widget_message_photo_wrap[^>]*background-image:url\('([^']+)'\)", ch
        )
        tm = re.search(r'tgme_widget_message_text[^>]*>(.*?)</div>', ch, re.S)
        lines = clean_caption(tm.group(1)) if tm else []
        dt = re.search(r'<time[^>]*datetime="([^"]+)"', ch)
        out.append(
            {"id": mid, "photos": photos, "lines": lines, "date": dt.group(1) if dt else ""}
        )
    out.sort(key=lambda x: x["id"])
    return out


def main():
    try:
        page = get("https://t.me/s/%s" % CHANNEL)
    except Exception as e:  # network trouble: do nothing, try again next run
        print("fetch failed:", e)
        return 0

    msgs = parse(page)
    if not msgs:
        print("no posts found (is the channel public?)")
        return 0

    os.makedirs("data", exist_ok=True)
    os.makedirs(IMG_DIR, exist_ok=True)

    state = {"last_id": 0, "posts": []}
    first_run = not os.path.exists(DATA)
    if not first_run:
        try:
            state = json.load(open(DATA, encoding="utf-8"))
        except Exception:
            state = {"last_id": 0, "posts": []}

    max_seen = max(m["id"] for m in msgs)

    if first_run and not BACKFILL:
        state["last_id"] = max_seen
        json.dump(state, open(DATA, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("first run: baseline set at post", max_seen, "(only new posts will be added)")
        return 0

    last_id = state.get("last_id", 0)
    have = {(p["id"], p.get("n", 0)) for p in state["posts"]}
    prev_caption = None  # (id, lines) for album photos without a caption
    new_posts = []

    for m in msgs:
        lines = m["lines"]
        if lines:
            prev_caption = (m["id"], lines)
        if not m["photos"]:
            continue
        if not BACKFILL and m["id"] <= last_id:
            continue
        if not lines and prev_caption and 0 < m["id"] - prev_caption[0] <= 9:
            lines = prev_caption[1]
        title = (lines[0] if lines else "Untitled")[:60]
        medium = (lines[1] if len(lines) > 1 else "")[:60]
        for n, url in enumerate(m["photos"]):
            if (m["id"], n) in have:
                continue
            fn = "%s/%d_%d.jpg" % (IMG_DIR, m["id"], n)
            try:
                data = get(url, binary=True)
            except Exception as e:
                print("image download failed:", url, e)
                continue
            if len(data) < 1000:
                continue
            open(fn, "wb").write(data)
            new_posts.append(
                {"id": m["id"], "n": n, "title": title, "medium": medium, "src": fn, "date": m["date"]}
            )

    if new_posts:
        state["posts"] = sorted(
            state["posts"] + new_posts, key=lambda p: (p["id"], p.get("n", 0)), reverse=True
        )
    state["last_id"] = max(last_id, max_seen)
    json.dump(state, open(DATA, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("added %d new photo(s)" % len(new_posts))
    return 0


if __name__ == "__main__":
    sys.exit(main())
