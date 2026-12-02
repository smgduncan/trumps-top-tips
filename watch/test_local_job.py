import datetime as dt
import fcntl
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from watch import local_job, test_atlas
from watch.storage import read, write

NOW = dt.datetime(2026, 12, 2, tzinfo=dt.timezone.utc)


class LocalJobTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.state = Path(self.temp.name)
        for module in (local_job.collect, local_job.desk, local_job.smart_money,
                       local_job.scorecard, local_job.health):
            p = patch.object(module, "OUT", self.state / module.OUT.name)
            p.start()
            self.addCleanup(p.stop)

    def pipeline(self):
        return {"status": "healthy", "alerts": [], "last_success_at": NOW.isoformat(),
                "post_count": 1, "latest_post_at": NOW.isoformat()}

    def test_initial_tick_runs_analysis_then_only_collects(self):
        with patch.object(local_job.refresh, "run", return_value=self.pipeline()) as full:
            first = local_job.tick(self.state, now=NOW)
            self.assertEqual(first["status"], "healthy")
            write(local_job.health.OUT, {**self.pipeline(), "watch_success_at": NOW.isoformat(),
                                        "smart_success_at": NOW.isoformat(), "errors": []})
            posts = {"posts": [{"post_id": "new"}], "latest_post_at": NOW.isoformat(), "fetched_count": 1}
            with patch.object(local_job.collect, "refresh", return_value=posts) as collect:
                second = local_job.tick(self.state, now=NOW + dt.timedelta(seconds=60))
                self.assertEqual(second["status"], "healthy")
                self.assertEqual(second["run_count"], 2)
                collect.assert_called_once()
            full.assert_called_once()
            local_job.tick(self.state, now=NOW + dt.timedelta(seconds=900))
            self.assertEqual(full.call_count, 2)

    def test_failed_collection_keeps_success_and_journal(self):
        write(self.state / "job.json", {"analysis_attempt_at": NOW.isoformat(),
                                       "collection_success_at": NOW.isoformat()})
        write(local_job.collect.OUT, {"posts": [{"post_id": "old"}]})
        with patch.object(local_job.collect, "refresh", side_effect=ValueError("Empty feed")):
            result = local_job.tick(self.state, now=NOW + dt.timedelta(seconds=60))
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["collection_success_at"], NOW.isoformat())
        self.assertEqual(read(local_job.collect.OUT, {})["posts"][0]["post_id"], "old")

    def test_pipeline_error_not_reported_as_success(self):
        failed = {**self.pipeline(), "status": "error", "alerts": ["Price error"],
                  "last_success_at": (NOW - dt.timedelta(minutes=1)).isoformat()}
        with patch.object(local_job.refresh, "run", return_value=failed):
            result = local_job.tick(self.state, now=NOW)
        self.assertNotIn("collection_success_at", result)
        self.assertNotIn("analysis_success_at", result)
        self.assertEqual(result["status"], "error")

    def test_atlas_publish_records_success_without_affecting_health(self):
        (self.state / "mongo.env").write_text("MONGO_URI=mongodb+srv://fake\n")
        with patch.object(local_job.refresh, "run", return_value=self.pipeline()), \
             patch.object(local_job.atlas, "publish", return_value=["posts.json"]) as publish:
            result = local_job.tick(self.state, now=NOW)
        self.assertEqual(result["status"], "healthy")
        self.assertEqual(result["published_at"], NOW.isoformat())
        self.assertNotIn("publish_error", result)
        publish.assert_called_once_with(self.state / "public", uri="mongodb+srv://fake")

    def test_atlas_publish_failure_keeps_collection_healthy(self):
        (self.state / "mongo.env").write_text("MONGO_URI=mongodb+srv://fake\n")
        with patch.object(local_job.refresh, "run", return_value=self.pipeline()), \
             patch.object(local_job.atlas, "publish", side_effect=TimeoutError("Atlas down")):
            result = local_job.tick(self.state, now=NOW)
        self.assertEqual(result["status"], "healthy")
        self.assertIn("Atlas down", result["publish_error"])
        self.assertNotIn("published_at", result)

    def test_publish_wires_uri_from_mongo_env_end_to_end(self):
        (self.state / "mongo.env").write_text("MONGO_URI=mongodb+srv://fake\nMONGO_DB=testdb\n")
        (self.state / "public").mkdir()
        write(self.state / "public" / "posts.json", {"posts": []})
        client = test_atlas.FakeClient()
        with patch.dict("os.environ", {}, clear=True), \
             patch.object(local_job.refresh, "run", return_value=self.pipeline()), \
             patch.object(local_job.atlas, "get_client", return_value=client) as get_client:
            result = local_job.tick(self.state, now=NOW)
        self.assertEqual(result["status"], "healthy")
        self.assertNotIn("publish_error", result)
        get_client.assert_called_once_with("mongodb+srv://fake")

    def test_no_publish_attempt_without_uri(self):
        with patch.object(local_job.refresh, "run", return_value=self.pipeline()), \
             patch.object(local_job.atlas, "publish") as publish:
            result = local_job.tick(self.state, now=NOW)
        publish.assert_not_called()
        self.assertNotIn("publish_error", result)

    def test_existing_isolated_journals_are_not_reseeded(self):
        public = self.state / "public"
        public.mkdir()
        write(public / "posts.json", {"posts": [{"post_id": "keep"}]})
        local_job.configure(self.state)
        self.assertEqual(local_job.collect.OUT, public / "posts.json")
        self.assertEqual(read(local_job.collect.OUT, {})["posts"][0]["post_id"], "keep")

    def test_real_entry_point_skips_locked_state_without_writing_journals(self):
        write(self.state / "job.json", {"run_count": 7})
        with (self.state / "job.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            result = subprocess.run(
                [sys.executable, "-m", "watch.local_job", "--state-dir", str(self.state)],
                cwd=local_job.ROOT, capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(read(self.state / "job.json", {})["run_count"], 7)
        self.assertFalse((self.state / "public").exists())
        self.assertIn("another tick holds the lock", (self.state / "job.log").read_text())


if __name__ == "__main__":
    unittest.main()
