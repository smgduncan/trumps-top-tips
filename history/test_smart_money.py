import datetime as dt
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from history import smart_money
from watch.storage import write

AT = dt.datetime(2026, 12, 1, 18, 25, tzinfo=dt.timezone.utc)
NOW = dt.datetime(2026, 12, 2, 10, tzinfo=dt.timezone.utc)


def bar(minutes, close, volume=100):
    return {"t": AT - dt.timedelta(minutes=minutes), "open": close - 0.5,
            "close": close, "volume": volume}


def events():
    return {
        "statements": [{"statement_id": "s", "headline": "Test", "stated_at": AT.isoformat()}],
        "reactions": [{"statement_id": "s", "reaction_id": "r", "asset": "NVDA",
                       "entry_price": 100.0, "exit_price": 110.0, "source_url": "https://example.com"}],
    }


class SmartMoneyTests(unittest.TestCase):
    def test_volume_windows_and_scenarios(self):
        # Twelve complete 5m bars in the preceding hour, plus a baseline and
        # a post-publication bar that must not enter either pre-event window.
        m5 = [bar(65, 98.0)] + [bar(minutes, 99.0, 100) for minutes in range(60, 5, -5)]
        m5 += [bar(5, 99.5, 200), bar(-5, 100.0, 9999)]
        daily = [(dt.date(2026, 11, 30), 90.0), (dt.date(2026, 12, 1), 110.0)]
        with patch.object(smart_money, "_daily_volume", return_value=7800):
            rows = smart_money.build_rows(events(), lambda *args: m5, lambda *args: daily, now=NOW)
        row = rows[0]
        self.assertEqual(row["pre_5m_volume"], 200)
        self.assertEqual(row["pre_1h_volume"], 1300)
        self.assertEqual(row["pre_5m_vs_typical"], 2.0)
        self.assertEqual(row["pre_1h_vs_typical"], 1.08)
        self.assertEqual(row["buy_1000_before"], 1106)
        self.assertEqual(row["buy_1000_after"], 1100)
        self.assertEqual(row["short_1000_before"], -106)
        self.assertEqual(row["short_1000_after"], -100)
        self.assertEqual(row["pre_5m_move_pct"], 0.505)
        self.assertFalse(row["time_estimated"])

    def test_date_only_uses_new_york_open_with_dst(self):
        at, estimated = smart_money.published("2025-08-04T00:00:00Z")
        self.assertTrue(estimated)
        self.assertEqual((at.hour, at.minute), (13, 30))
        winter, _ = smart_money.published("2026-12-01T00:00:00Z")
        self.assertEqual((winter.hour, winter.minute), (14, 30))

    def test_no_hourly_fallback_for_five_minute_fields(self):
        def intra(symbol, interval, period):
            return [] if interval == "5m" else [bar(60, 98.0), bar(0, 99.0)]
        with patch.object(smart_money, "_daily_volume", return_value=7800):
            row = smart_money.build_rows(events(), intra, lambda *a: [], now=NOW)[0]
        self.assertIsNone(row["pre_5m_volume"])
        self.assertIsNone(row["price_t5"])
        self.assertIsNone(row["buy_1000_before"])
        self.assertEqual(row["pre_1h_volume"], 100)
        self.assertEqual(row["intraday_resolution"], "1h")

    def test_complete_bars_only_and_non_aligned_publication(self):
        bars = [bar(10, 99.0), bar(5, 100.0), bar(0, 120.0, 9000)]
        at = AT - dt.timedelta(minutes=2)
        # The latest bar completed before publication is the five-minute window.
        self.assertEqual(smart_money.volume_before(bars, at, 5), 100)
        self.assertIsNone(smart_money.volume_before(bars, at - dt.timedelta(minutes=4), 5))
        self.assertEqual(smart_money.price_before(bars, at), 99.0)
        self.assertIsNone(smart_money.price_before(bars, AT + dt.timedelta(hours=6)))
        with patch.object(smart_money, "_daily_volume", return_value=7800):
            row = smart_money.build_rows(events(), lambda *a: bars, lambda *a: [],
                                         now=AT + dt.timedelta(minutes=1))[0]
        self.assertEqual(row["pre_5m_volume"], 100)
        self.assertIsNone(row["audusd_after"])

    def test_neutral_multi_company_posts_reach_smart_money(self):
        posts = [{"post_id": "p", "text": "Nvidia and Intel met today",
                  "url": "https://example.com/p", "published_at": AT.isoformat(),
                  "first_seen_at": NOW.isoformat()}]
        result = smart_money.live_events(posts, [])
        self.assertEqual([r["asset"] for r in result["reactions"]], ["NVDA", "INTC"])
        self.assertTrue(result["statements"][0]["exact_time"])
        posts[0]["text"] = "Super Intelligence will win"
        self.assertEqual(smart_money.live_events(posts, [])["reactions"], [])

    def test_failures_do_not_discard_successful_five_minute_data(self):
        def intra(symbol, interval, period):
            if symbol == "GBPUSD=X":
                raise ValueError("Unavailable")
            return [bar(10, 99.0), bar(5, 100.0), bar(-5, 101.0)]
        with patch.object(smart_money, "_daily_volume", return_value=7800):
            row = smart_money.build_rows(events(), intra, lambda *a: [], now=NOW)[0]
        self.assertEqual(row["pre_5m_volume"], 100)
        self.assertEqual(row["data_status"], "partial")
        self.assertIsNone(row["gbpusd_before"])
        self.assertTrue(row["errors"])

    def test_no_daily_close_before_the_session_finishes(self):
        data = events()
        data["reactions"][0].update({"origin": "live", "entry_price": None, "exit_price": None})
        bars = [bar(5, 99.0), bar(-5, 100.0)]
        with patch.object(smart_money, "_daily_volume", return_value=7800):
            row = smart_money.build_rows(data, lambda *a: bars,
                lambda *a: [(AT.date(), 110.0)], now=AT + dt.timedelta(minutes=15))[0]
        self.assertEqual(row["price_after"], 100.0)
        self.assertIsNone(row["exit_price"])
        self.assertIsNone(row["buy_1000_after"])

    def test_preserves_prices_and_archive_during_rolling_data_outage(self):
        posts = [{"post_id": "p", "text": "Intel met today", "published_at": AT.isoformat(),
                  "first_seen_at": NOW.isoformat(), "url": "https://example.com/p"}]
        old_live = {"reaction_id": "live:p:INTC", "published_at": AT.isoformat(), "origin": "live",
                    "price_t5": 100.0, "price_after": 105.0, "exit_price": None}
        archive = {"reaction_id": "archive", "published_at": "2025-01-01T00:00:00Z"}
        fetched = {"reaction_id": "live:p:INTC", "published_at": AT.isoformat(), "origin": "live",
                   "price_t5": None, "price_after": None, "exit_price": 110.0,
                   "errors": ["Unavailable"], "data_status": "price_error"}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "smart.json"
            write(path, {"rows": [archive, old_live]})
            with patch.object(smart_money, "OUT", path), \
                 patch.object(smart_money, "build_rows", return_value=[fetched]) as build:
                result = smart_money.refresh(posts=posts, signals=[], now=NOW)
        self.assertEqual(build.call_count, 1)
        row = result["rows"][0]
        self.assertEqual(row["price_t5"], 100.0)
        self.assertEqual(row["buy_1000_before"], 1100)
        self.assertEqual(row["buy_1000_after"], 1048)
        self.assertIn(archive, result["rows"])

    def test_cache_is_scoped_to_each_refresh(self):
        calls = []
        data = events()
        data["reactions"].append({**data["reactions"][0], "statement_id": "s2", "reaction_id": "r2"})
        data["statements"].append({**data["statements"][0], "statement_id": "s2"})
        def intra(*args):
            calls.append(args)
            return [bar(5, 100.0)]
        with patch.object(smart_money, "_daily_volume", return_value=7800):
            smart_money.build_rows(data, intra, lambda *a: [], now=NOW)
            smart_money.build_rows(data, intra, lambda *a: [], now=NOW)
        self.assertEqual(calls.count(("NVDA", "5m", "60d")), 2)


if __name__ == "__main__":
    unittest.main()
