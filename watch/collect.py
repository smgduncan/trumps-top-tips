"""Persist all public RSS posts, independently of the signal filter."""
import datetime as dt
from pathlib import Path

from watch import desk
from watch.storage import read, write

OUT = Path(__file__).resolve().parent.parent / "public" / "posts.json"


def run(feed_xml=None, now=None, existing=None):
    now = now or dt.datetime.now(dt.timezone.utc)
    incoming = desk.parse_feed(feed_xml if feed_xml is not None else desk.fetch(desk.FEED))
    valid = [p for p in incoming if p["post_id"] and desk.published_dt(p["published"])]
    if not valid:
        raise ValueError("Feed returned no dated posts; previous archive was retained")
    existing = existing if existing is not None else read(OUT, {"posts": []})
    posts = {p["post_id"]: p for p in existing.get("posts", [])}
    for post in valid:
        old = posts.get(post["post_id"], {})
        posts[post["post_id"]] = {
            **post,
            "published_at": desk.published_dt(post["published"]).isoformat(),
            "first_seen_at": old.get("first_seen_at", now.isoformat()),
        }
    return {
        "as_of": now.isoformat(), "source": desk.FEED,
        "latest_post_at": max(p["published_at"] for p in posts.values()),
        "fetched_count": len(valid), "invalid_count": len(incoming) - len(valid),
        "posts": sorted(posts.values(), key=lambda p: p["published_at"]),
    }


def refresh(now=None):
    result = run(now=now)
    write(OUT, result)
    return result
