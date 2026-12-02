import datetime as dt
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from watch import browser_job, browser_source
from watch.storage import read, write

NOW = dt.datetime(2026, 12, 2, tzinfo=dt.timezone.utc)
POST = {"id": "117713602284926155", "created_at": "2026-12-01T23:17:07.052Z",
        "account": {"id": browser_source.ACCOUNT, "username": "realDonaldTrump"},
        "content": "<p>NVIDIA &amp; jobs</p>", "media_attachments": []}


class BrowserTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.state = Path(self.temp.name)

    def test_direct_text_precise_time_and_repost_attribution(self):
        post = browser_source.normalise(POST)
        self.assertEqual(post["text"], "NVIDIA & jobs")
        self.assertEqual(post["published_at"], "2026-12-01T23:17:07.052000+00:00")
        original = {**POST, "id": "111", "account": {"id": "other", "username": "someone"}}
        repost = browser_source.normalise({**POST, "reblog": original})
        self.assertEqual(repost["kind"], "repost")
        self.assertEqual(repost["original_author"], "someone")
        self.assertEqual(repost["original_post_id"], "111")
        self.assertEqual(repost["post_id"], POST["id"])

    def test_unexpected_author_or_naive_time_is_rejected(self):
        for post in ({**POST, "account": {"id": "other"}},
                     {**POST, "created_at": "2026-12-02T00:00:00"}):
            with self.assertRaises(ValueError):
                browser_source.normalise(post)

    def test_success_preserves_first_seen_and_retains_old_posts(self):
        write(self.state / "posts.json", {"posts": [{"post_id": "old",
              "published_at": "2026-11-01T00:00:00+00:00", "first_seen_at": NOW.isoformat()}]})
        result = {"statuses": [POST], "blocked": False}
        with patch.object(browser_source, "fetch", return_value=result) as fetch:
            browser_job.tick(self.state, NOW)
            first = read(self.state / "posts.json", {})
            browser_job.tick(self.state, NOW + dt.timedelta(seconds=60))
            fetch.assert_called_once()
            browser_job.tick(self.state, NOW + dt.timedelta(seconds=300))
        second = read(self.state / "posts.json", {})
        self.assertEqual(len(second["posts"]), 2)
        self.assertEqual(first["posts"][-1]["first_seen_at"], second["posts"][-1]["first_seen_at"])

    def test_block_latches_pause_and_keeps_old_journal(self):
        write(self.state / "posts.json", {"posts": [{"post_id": "keep"}]})
        result = {"statuses": [], "blocked": True, "reason": "HTTP 403",
                  "initial_cookie_count": 0, "authorization_requests": 0}
        with patch.object(browser_source, "fetch", return_value=result) as fetch:
            first = browser_job.tick(self.state, NOW)
            second = browser_job.tick(self.state, NOW + dt.timedelta(days=1))
            fetch.assert_called_once()
        self.assertTrue(first["paused"])
        self.assertEqual(second, first)
        self.assertEqual(read(self.state / "posts.json", {})["posts"][0]["post_id"], "keep")

    def test_error_backs_off_and_preserves_last_success(self):
        write(self.state / "job.json", {"last_success_at": NOW.isoformat()})
        with patch.object(browser_source, "fetch", side_effect=TimeoutError("Browser timeout")) as fetch:
            first = browser_job.tick(self.state, NOW)
            browser_job.tick(self.state, NOW + dt.timedelta(seconds=300))
            fetch.assert_called_once()
        self.assertEqual(first["last_success_at"], NOW.isoformat())
        self.assertFalse(first["paused"])
        self.assertEqual(first["next_attempt_at"], (NOW + dt.timedelta(seconds=900)).isoformat())

    def test_all_records_validated_before_writing(self):
        write(self.state / "posts.json", {"posts": [{"post_id": "keep"}]})
        result = {"blocked": False, "statuses": [POST, {**POST, "id": "invalid"}]}
        with patch.object(browser_source, "fetch", return_value=result):
            status = browser_job.tick(self.state, NOW)
        self.assertEqual(status["status"], "error")
        self.assertEqual(read(self.state / "posts.json", {})["posts"][0]["post_id"], "keep")

    def test_barriers_and_exact_endpoint_selection(self):
        self.assertIn("Login wall", browser_source.page_barrier(
            "https://truthsocial.com/login", "Sign in", ""))
        self.assertIn("challenge", browser_source.page_barrier(
            browser_source.PROFILE, "Just a moment...", ""))
        self.assertTrue(browser_source.critical_path(
            "https://truthsocial.com/api/v1/accounts/lookup?acct=realDonaldTrump"))
        self.assertFalse(browser_source.critical_path(
            "https://other.example/api/v1/accounts/lookup"))

    def test_paused_real_entry_point_does_not_need_browser_dependency(self):
        write(self.state / "job.json", {"paused": True, "status": "blocked", "reason": "HTTP 403"})
        result = subprocess.run([sys.executable, "-m", "watch.browser_job",
                                 "--state-dir", str(self.state)],
                                cwd=Path(__file__).resolve().parent.parent,
                                capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertFalse((self.state / "posts.json").exists())
        self.assertTrue(read(self.state / "job.json", {})["paused"])


if __name__ == "__main__":
    unittest.main()
