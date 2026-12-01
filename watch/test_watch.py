import datetime as dt
import unittest
from unittest.mock import patch

from watch import desk as watch


SAMPLE = b'''<?xml version="1.0"?><rss version="2.0"><channel>
<item><title>Truth</title><description>Nvidia is great, we made a great deal!</description>
<link>https://truthsocial.com/@realDonaldTrump/1</link><guid>1</guid>
<pubDate>Wed, 25 Nov 2026 15:00:00 GMT</pubDate></item>
<item><title>Truth</title><description>Unrelated lunch post</description>
<link>https://truthsocial.com/@realDonaldTrump/2</link><guid>2</guid>
<pubDate>Wed, 25 Nov 2026 15:00:00 GMT</pubDate></item>
</channel></rss>'''


class WatchTests(unittest.TestCase):
    def test_parse_and_classify(self):
        posts = watch.parse_feed(SAMPLE)
        self.assertEqual(len(posts), 2)
        self.assertIn("Nvidia", posts[0]["text"])
        hit = watch.classify(posts[0]["text"])
        self.assertEqual((hit["asset"], hit["direction"]), ("NVDA", "buy"))
        self.assertIsNone(watch.classify(posts[1]["text"]))

    def test_five_minute_rule(self):
        now = dt.datetime(2026, 11, 25, 15, 4, tzinfo=dt.timezone.utc)
        post = {"post_id": "1", "published": "Wed, 25 Nov 2026 15:00:00 GMT",
                "text": "Nvidia is great, great deal", "url": "https://example.com/1"}
        self.assertIsNone(watch.build_signal(post, now))
        with patch.object(watch, "bars", return_value=[]):
            later = watch.build_signal(post, now + dt.timedelta(minutes=2))
        self.assertIsNotNone(later)
        self.assertEqual(later["asset"], "NVDA")

    def test_session_helpers(self):
        self.assertFalse(watch.is_rth(dt.datetime(2026, 11, 25, 23, 0, tzinfo=dt.timezone.utc)))
        self.assertTrue(watch.is_rth(dt.datetime(2026, 11, 25, 15, 0, tzinfo=dt.timezone.utc)))
        nxt = watch.next_open(dt.datetime(2026, 11, 28, 10, 0, tzinfo=dt.timezone.utc))
        self.assertEqual(nxt.astimezone(watch.NY).weekday(), 0)

    def test_whole_company_names(self):
        for text in ("Super Intelligence will always win out over Artificial Intelligence.",
                     "A great Dellusional idea", "The best pineapple", "great intellection"):
            self.assertIsNone(watch.classify(text), text)
        self.assertEqual(watch.classify("Great news for INTEL!")["asset"], "INTC")
        self.assertEqual(watch.classify("Great deal for F-35")["asset"], "LMT")
        self.assertEqual([x["asset"] for x in watch.matched_targets("Nvidia and Intel")],
                         ["NVDA", "INTC"])

    def test_close_not_frozen_during_session(self):
        entry = dt.datetime(2026, 11, 25, 15, tzinfo=dt.timezone.utc)
        with patch.object(watch, "bars", return_value=[(entry, 21.0)]):
            self.assertEqual(watch.marks("INTC", entry, entry + dt.timedelta(hours=1)), {})
            self.assertEqual(watch.marks("INTC", entry, entry + dt.timedelta(hours=7))["close"], 21.0)

    def test_five_minutes_crossing_close_uses_next_session(self):
        post = {"post_id": "late", "published": "Wed, 25 Nov 2026 20:58:00 GMT",
                "text": "Intel great deal", "url": "https://example.com/late"}
        with patch.object(watch, "bars", return_value=[]):
            result = watch.build_signal(post, dt.datetime(2026, 11, 25, 21, 10, tzinfo=dt.timezone.utc))
        self.assertEqual(result["entry_target"], "2026-11-26T14:30:00+00:00")

    def test_pending_entry_survives_refetch(self):
        post = {"post_id": "p", "published": "Wed, 25 Nov 2026 15:00:00 GMT",
                "text": "Intel great deal", "url": "https://example.com/p"}
        old = {"entry_price": 20.0, "benchmark_entry_price": 100.0,
               "observed_at": "2026-11-25T15:10:00+00:00", "close_return_pct": 5.0,
               "close_price": 21.0, "excess_close_pct": 3.0}
        daily = [(dt.datetime(2026, 11, 25, 14, 30, tzinfo=dt.timezone.utc), 22.0),
                 (dt.datetime(2026, 11, 27, 14, 30, tzinfo=dt.timezone.utc), 23.0),
                 (dt.datetime(2026, 11, 30, 14, 30, tzinfo=dt.timezone.utc), 24.0)]
        with patch.object(watch, "bars", return_value=daily):
            result = watch.build_signal(post, dt.datetime(2026, 11, 30, 22, tzinfo=dt.timezone.utc), old)
        self.assertEqual(result["entry_price"], 20.0)
        self.assertEqual(result["observed_at"], old["observed_at"])
        self.assertEqual(result["close_return_pct"], 5.0)
        self.assertEqual(result["close_price"], 21.0)
        self.assertEqual(result["t2_return_pct"], 20.0)

    def test_price_and_merge(self):
        series = [(dt.datetime(2026, 11, 25, 15, 0, tzinfo=dt.timezone.utc), 10.0),
                  (dt.datetime(2026, 11, 25, 15, 5, tzinfo=dt.timezone.utc), 11.0)]
        target = dt.datetime(2026, 11, 25, 15, 2, tzinfo=dt.timezone.utc)
        self.assertEqual(watch.price_at_or_after(series, target, series[-1][0]), 11.0)
        a = {"signal_id": "x", "status": "closed", "close_return_pct": 4.0}
        b = {"signal_id": "x", "status": "pending_price", "close_return_pct": None}
        self.assertEqual(watch.merge([a], [b]), [a])
        self.assertEqual(watch.merge([a], [{**a, "close_return_pct": 99.0}]), [a])

    def test_build_signal_with_market_bars(self):
        post = {"post_id": "77", "published": "Wed, 25 Nov 2026 15:00:00 GMT",
                "text": "Intel is a great deal", "url": "https://example.com/77"}
        now = dt.datetime(2026, 11, 27, 21, 0, tzinfo=dt.timezone.utc)
        five = [(dt.datetime(2026, 11, 25, 15, 5, tzinfo=dt.timezone.utc), 20.0)]
        daily = [(dt.datetime(2026, 11, 25, 14, 30, tzinfo=dt.timezone.utc), 21.0),
                 (dt.datetime(2026, 11, 26, 14, 30, tzinfo=dt.timezone.utc), 22.0),
                 (dt.datetime(2026, 11, 27, 14, 30, tzinfo=dt.timezone.utc), 23.0)]
        with patch.object(watch, "bars", side_effect=lambda *a: five if a[1] == "5m" else daily):
            signal = watch.build_signal(post, now)
        self.assertEqual(signal["asset"], "INTC")
        self.assertEqual(signal["status"], "closed")
        self.assertEqual(signal["close_return_pct"], 5.0)
        self.assertEqual(signal["t2_return_pct"], 15.0)


if __name__ == "__main__":
    unittest.main()
