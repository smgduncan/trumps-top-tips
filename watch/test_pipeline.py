import datetime as dt
import json
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from watch import collect, desk, health, refresh
from watch.storage import write

NOW = dt.datetime(2026, 12, 2, 10, tzinfo=dt.timezone.utc)


def feed(count=60):
    items = [
        f"<item><guid>{i}</guid><link>https://example.com/{i}</link>"
        f"<title>Post {i}</title><description>{'Intel great deal' if i == 0 else 'Lunch'}</description>"
        "<pubDate>Tue, 01 Dec 2026 15:00:00 GMT</pubDate></item>"
        for i in range(count)
    ]
    return ("<rss><channel>" + "".join(items) + "</channel></rss>").encode()


class PipelineTests(unittest.TestCase):
    def test_all_posts_retained_and_first_seen_stable(self):
        first = collect.run(feed(), NOW, {"posts": []})
        second = collect.run(feed(1), NOW + dt.timedelta(hours=1), first)
        self.assertEqual(len(second["posts"]), 60)
        self.assertEqual(second["posts"][0]["first_seen_at"], NOW.isoformat())
        self.assertEqual(second["fetched_count"], 1)

    def test_empty_and_malformed_feeds_fail(self):
        with self.assertRaises(ValueError):
            collect.run(b"<rss><channel/></rss>", NOW, {"posts": []})
        with self.assertRaises(Exception):
            collect.run(b"not xml", NOW, {"posts": []})

    def test_oldest_match_not_dropped_by_first_40_limit(self):
        posts = desk.parse_feed(feed())
        posts.reverse()
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(desk, "OUT", Path(directory) / "watch.json"), \
                 patch.object(desk, "bars", return_value=[]):
                result = desk.run(posts=posts, now=NOW)
        self.assertEqual([s["post_id"] for s in result["signals"]], ["0"])

    def test_pending_post_outside_feed_and_false_signal_migration(self):
        old = {
            "signal_id": "p-INTC", "post_id": "p", "post_url": "https://example.com/p",
            "published_at": "2026-12-01T15:00:00+00:00", "observed_at": "2026-12-01T15:10:00+00:00",
            "headline": "Intel is a great deal", "asset": "INTC", "status": "mark_pending",
            "entry_price": 20.0,
        }
        false = {**old, "signal_id": "f-INTC", "post_id": "f", "headline": "Super Intelligence will win"}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "watch.json"
            write(path, {"signals": [old, false]})
            with patch.object(desk, "OUT", path), patch.object(desk, "bars", return_value=[]):
                result = desk.run(posts=[], now=NOW)
                write(path, result)
                again = desk.run(posts=[], now=NOW)
        self.assertEqual(result["signals"][0]["entry_price"], 20.0)
        self.assertEqual(result["signals"][0]["observed_at"], old["observed_at"])
        self.assertEqual(result["rejected_signals"][0]["post_id"], "f")
        self.assertEqual(len(again["rejected_signals"]), 1)

    def test_health_detects_failed_and_missed_runs_and_source_lag(self):
        status = {"last_success_at": NOW.isoformat(), "watch_success_at": NOW.isoformat(),
                  "smart_success_at": NOW.isoformat(), "latest_post_at": NOW.isoformat(), "errors": []}
        self.assertEqual(health.problems(status, NOW), [])
        self.assertEqual(len(health.problems(status, NOW + dt.timedelta(minutes=121))), 3)
        self.assertEqual(len(health.problems(status, NOW + dt.timedelta(hours=73))), 4)
        self.assertIn("Feed failed", health.problems({**status, "errors": ["Feed failed"]}, NOW))

    def test_feed_failure_preserves_journals_and_records_health(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            posts_path, watch_path, smart_path = [root / f"{name}.json" for name in ("posts", "watch", "smart")]
            write(posts_path, {"posts": []})
            write(watch_path, {"signals": []})
            write(smart_path, {"rows": [{"reaction_id": "old"}]})
            with patch.object(collect, "OUT", posts_path), patch.object(desk, "OUT", watch_path), \
                 patch.object(refresh.smart_money, "OUT", smart_path), patch.object(health, "OUT", root / "health.json"), \
                 patch.object(refresh.scorecard, "OUT", root / "scorecard.json"), \
                 patch.object(collect, "refresh", side_effect=ValueError("Empty feed")), \
                 patch.object(refresh.smart_money, "refresh", side_effect=ValueError("Price outage")), \
                 patch("sys.stdout", new_callable=io.StringIO):
                result = refresh.run(NOW)
            self.assertEqual(result["status"], "error")
            self.assertNotIn("last_success_at", result)
            self.assertEqual(json.loads(smart_path.read_text())["rows"], [{"reaction_id": "old"}])
            self.assertEqual(json.loads(posts_path.read_text())["posts"], [])


if __name__ == "__main__":
    unittest.main()
