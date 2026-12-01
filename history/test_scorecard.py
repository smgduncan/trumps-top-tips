import datetime as dt
import unittest

from history import scorecard

NOW = dt.datetime(2026, 12, 2, 10, tzinfo=dt.timezone.utc)


def signal(asset, entry, close, excess, direction="buy", t2=None):
    return {"asset": asset, "entry_at": entry, "direction": direction, "published_at": NOW.isoformat(),
            "close_return_pct": close, "excess_close_pct": excess,
            "t2_return_pct": t2, "excess_t2_pct": None}


class ScorecardTests(unittest.TestCase):
    def test_shared_entries_count_once_and_avoid_is_short(self):
        signals = [signal("NVDA", "a", 3.0, 2.0), signal("NVDA", "a", 3.0, 2.0),
                   signal("INTC", "b", -1.0, -0.5, "avoid")]
        edge = scorecard.signal_edge(signals)["close"]
        self.assertEqual(edge["raw"]["n"], 2)
        self.assertEqual(edge["raw"]["mean_pct"], 2.0)
        self.assertEqual(edge["raw"]["hit_rate_pct"], 100.0)
        self.assertEqual(edge["raw"]["net_mean_pct"], 1.9)
        self.assertEqual(edge["break_even_cost_bps"], 200)
        self.assertIn("Insufficient sample", edge["raw"]["verdict"])
        self.assertEqual(scorecard.signal_edge(signals)["t2"]["raw"]["n"], 0)

    def test_verdicts_need_sample_and_significance(self):
        strong = scorecard.summarise([1.0 + i % 3 * 0.1 for i in range(20)], 0.1)
        self.assertIn("statistically", strong["verdict"])
        noisy = scorecard.summarise([5.0, -4.8] * 10, 0.1)
        self.assertEqual(noisy["verdict"], "No edge after costs")
        self.assertEqual(scorecard.summarise([])["n"], 0)

    def test_priced_in_gap_and_move_left(self):
        rows = [{"price_t5": 100.0, "price_after": 102.0, "exit_price": 104.0},
                {"price_t5": 100.0, "price_after": 99.0, "exit_price": 96.0},
                {"price_t5": 100.0, "price_after": 100.1, "exit_price": 100.2},
                {"price_t5": None, "price_after": 1.0, "exit_price": 2.0}]
        result = scorecard.priced_in(rows)
        self.assertEqual(result["n"], 2)
        # Up move: 2% of a 4% move gone; down move: 1% of a 4% move gone.
        self.assertEqual(result["median_entry_gap_pct"], 1.5)
        self.assertEqual(result["median_move_left_pct"], 62.5)

    def test_latency_excludes_backfill(self):
        def post(published, seen):
            return {"published_at": published.isoformat(), "first_seen_at": seen.isoformat(), "text": ""}
        backfill = NOW - dt.timedelta(days=1)
        posts = [post(backfill - dt.timedelta(days=3), backfill),
                 post(NOW, NOW + dt.timedelta(minutes=10)),
                 post(NOW, NOW + dt.timedelta(minutes=40))]
        result = scorecard.latency(posts)
        self.assertEqual(result["n"], 2)
        self.assertEqual(result["median_minutes"], 25.0)
        self.assertEqual(result["within_15_minutes_pct"], 50.0)
        self.assertEqual(scorecard.latency(posts[:1])["n"], 0)

    def test_opportunity_counts_session_mentions(self):
        posts = [{"published_at": "2026-12-01T15:00:00+00:00", "text": "Great news for Intel"},
                 {"published_at": "2026-12-01T03:00:00+00:00", "text": "Nvidia tonight"},
                 {"published_at": "2026-12-01T15:00:00+00:00", "text": "Super Intelligence"},
                 {"published_at": "2026-11-01T15:00:00+00:00", "text": "Old Intel post"}]
        result = scorecard.opportunity(posts, [], NOW)
        self.assertEqual((result["posts"], result["company_mentions"], result["mentions_in_session"]), (3, 2, 1))

    def test_curated_excludes_mismatched_rows(self):
        result = scorecard.curated([{"excess_return_pct": 2.0}, {"excess_return_pct": 50.0, "data_mismatch": True}])
        self.assertEqual(result["n"], 1)
        self.assertIn("hindsight", result["caveat"])


if __name__ == "__main__":
    unittest.main()
