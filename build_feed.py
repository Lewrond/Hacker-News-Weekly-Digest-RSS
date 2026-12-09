#!/usr/bin/env python3
"""Build a weekly RSS digest of the most popular Hacker News stories.

Each feed item covers one ISO week (Monday 00:00 UTC to the following Monday)
and lists that week's top stories by points, taken from the HN Algolia API.
History is kept in data/digests.json; the feed is written to docs/feed.xml,
and each week also gets its own page, docs/weeks/<week>.html, which its feed
item links to (so readers that open the link get that week's list).

Usage:
  python build_feed.py               # add last completed week
  python build_feed.py --backfill 4  # (re)build the last 4 completed weeks
"""
import argparse
import html
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime

# ---- settings -------------------------------------------------------------
TOP_N = 30                 # stories per weekly digest
MIN_POINTS = 100           # ignore stories below this when fetching
KEEP_WEEKS = 26            # how many weekly items stay in the feed
FEED_TITLE = "Hacker News Weekly Top Stories"
FEED_DESC = f"The {TOP_N} most upvoted Hacker News stories of each week."
SITE_URL = os.environ.get("SITE_URL", "https://example.github.io/hn-weekly/")
# ---------------------------------------------------------------------------

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA_FILE = os.path.join(ROOT, "data", "digests.json")
FEED_FILE = os.path.join(ROOT, "docs", "feed.xml")
WEEKS_DIR = os.path.join(ROOT, "docs", "weeks")
API = "https://hn.algolia.com/api/v1/search"


def week_start(dt):
    """Monday 00:00 UTC of the week containing dt."""
    d = dt.astimezone(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    return d - timedelta(days=d.weekday())


def fetch_json(url, tries=4):
    for attempt in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "hn-weekly-rss"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except Exception as e:  # network hiccup: back off and retry
            if attempt == tries - 1:
                raise
            print(f"retrying after error: {e}", file=sys.stderr)
            time.sleep(2 ** attempt * 3)


def fetch_week(start):
    """Return the top stories created in [start, start + 7 days)."""
    end = start + timedelta(days=7)
    filters = (f"created_at_i>={int(start.timestamp())},"
               f"created_at_i<{int(end.timestamp())},points>={MIN_POINTS}")
    hits, page = [], 0
    while True:
        q = urllib.parse.urlencode({"tags": "story", "numericFilters": filters,
                                    "hitsPerPage": 1000, "page": page})
        data = fetch_json(f"{API}?{q}")
        hits.extend(data.get("hits", []))
        page += 1
        if page >= data.get("nbPages", 0):
            break
    stories = []
    for h in hits:
        oid = h.get("objectID")
        title = h.get("title")
        if not oid or not title:
            continue
        stories.append({
            "id": oid,
            "title": title,
            "url": h.get("url") or f"https://news.ycombinator.com/item?id={oid}",
            "points": h.get("points") or 0,
            "comments": h.get("num_comments") or 0,
            "author": h.get("author") or "",
        })
    stories.sort(key=lambda s: (-s["points"], -s["comments"]))
    return stories[:TOP_N]


def domain(url):
    host = urllib.parse.urlparse(url).netloc.lower()
    return host[4:] if host.startswith("www.") else host


def render_item_html(stories):
    rows = []
    for s in stories:
        hn = f"https://news.ycombinator.com/item?id={s['id']}"
        dom = domain(s["url"])
        dom_txt = f" <small>({html.escape(dom)})</small>" if dom != "news.ycombinator.com" else ""
        rows.append(
            f'<li><a href="{html.escape(s["url"])}">{html.escape(s["title"])}</a>{dom_txt}<br/>'
            f'<small>{s["points"]} points · <a href="{hn}">{s["comments"]} comments</a></small></li>'
        )
    return "<ol>\n" + "\n".join(rows) + "\n</ol>"


def x(s):
    """Escape text for XML."""
    return html.escape(s, quote=True)


def week_title(d):
    start = datetime.fromisoformat(d["week_start"])
    end = start + timedelta(days=6)
    return f"Top HN stories: {start:%d %b} – {end:%d %b %Y}"


def week_url(key):
    return SITE_URL.rstrip("/") + f"/weeks/{key}.html"


def render_week_page(key, d):
    title = html.escape(week_title(d))
    pub = (datetime.fromisoformat(d["week_start"]) + timedelta(days=7)).date().isoformat()
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<meta property="og:title" content="{title}">
<meta property="og:type" content="article">
<meta property="article:published_time" content="{pub}">
<link rel="canonical" href="{html.escape(week_url(key))}">
<link rel="alternate" type="application/rss+xml" title="{html.escape(FEED_TITLE)}" href="../feed.xml">
<style>body{{font:16px/1.5 system-ui,sans-serif;max-width:40rem;margin:3rem auto;padding:0 1rem}}li{{margin:.5em 0}}</style>
</head>
<body>
<article>
<h1>{title}</h1>
<p>The {len(d["stories"])} most upvoted Hacker News stories posted this week.</p>
{render_item_html(d["stories"])}
</article>
</body>
</html>
"""


def write_week_pages(digests):
    """One page per week in the feed; pages for weeks no longer kept are removed."""
    os.makedirs(WEEKS_DIR, exist_ok=True)
    for key, d in digests.items():
        with open(os.path.join(WEEKS_DIR, f"{key}.html"), "w", encoding="utf-8") as f:
            f.write(render_week_page(key, d))
    for name in os.listdir(WEEKS_DIR):
        if name.endswith(".html") and name[:-5] not in digests:
            os.remove(os.path.join(WEEKS_DIR, name))


def render_feed(digests):
    now = format_datetime(datetime.now(timezone.utc))
    items = []
    for key in sorted(digests, reverse=True):
        d = digests[key]
        start = datetime.fromisoformat(d["week_start"])
        pub = format_datetime(start + timedelta(days=7))  # published after week ends
        title = week_title(d)
        body = render_item_html(d["stories"])
        items.append(f"""  <item>
    <title>{x(title)}</title>
    <link>{x(week_url(key))}</link>
    <guid isPermaLink="false">hn-weekly-{key}</guid>
    <pubDate>{pub}</pubDate>
    <description>{x(body)}</description>
  </item>""")
    feed_url = SITE_URL.rstrip("/") + "/feed.xml"
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">
<channel>
  <title>{x(FEED_TITLE)}</title>
  <link>{x(SITE_URL)}</link>
  <description>{x(FEED_DESC)}</description>
  <language>en</language>
  <lastBuildDate>{now}</lastBuildDate>
  <atom:link href="{x(feed_url)}" rel="self" type="application/rss+xml"/>
{chr(10).join(items)}
</channel>
</rss>
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--backfill", type=int, default=1,
                    help="number of completed weeks to (re)build")
    args = ap.parse_args()

    digests = {}
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, encoding="utf-8") as f:
            digests = json.load(f)

    this_week = week_start(datetime.now(timezone.utc))
    for i in range(args.backfill, 0, -1):
        start = this_week - timedelta(weeks=i)
        key = f"{start.isocalendar().year}-W{start.isocalendar().week:02d}"
        stories = fetch_week(start)
        if not stories:
            print(f"{key}: no stories returned, skipping", file=sys.stderr)
            continue
        digests[key] = {"week_start": start.isoformat(), "stories": stories}
        print(f"{key}: {len(stories)} stories (top: {stories[0]['points']} pts)")

    # trim history
    for key in sorted(digests)[:-KEEP_WEEKS]:
        del digests[key]

    os.makedirs(os.path.dirname(DATA_FILE), exist_ok=True)
    os.makedirs(os.path.dirname(FEED_FILE), exist_ok=True)
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(digests, f, indent=1, ensure_ascii=False)
    write_week_pages(digests)
    with open(FEED_FILE, "w", encoding="utf-8") as f:
        f.write(render_feed(digests))
    print(f"wrote {FEED_FILE} with {len(digests)} weekly items")


if __name__ == "__main__":
    main()
