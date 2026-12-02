import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from watch import atlas
from watch.storage import write

ROOT = Path(__file__).resolve().parent.parent


def load_api():
    spec = importlib.util.spec_from_file_location("journal_api", ROOT / "api" / "journal.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeCollection:
    def __init__(self):
        self.docs = {}

    def replace_one(self, flt, doc, upsert=False):
        assert upsert
        self.docs[flt["_id"]] = doc

    def find_one(self, flt):
        return self.docs.get(flt["_id"])


class FakeDB:
    def __init__(self, collection):
        self.collection = collection

    def __getitem__(self, name):
        assert name == atlas.COLLECTION
        return self.collection


class FakeClient:
    def __init__(self):
        self.collection = FakeCollection()
        self.closed = False

    def __getitem__(self, name):
        assert name == atlas.db_name()
        return FakeDB(self.collection)

    def close(self):
        self.closed = True


class AtlasTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.state = Path(self.temp.name)

    def test_env_file_parses_quotes_and_comments(self):
        path = self.state / "mongo.env"
        path.write_text('# comment\nMONGO_URI="mongodb+srv://x"\nPLAIN=value\nbroken\n')
        self.assertEqual(atlas.load_env_file(path),
                         {"MONGO_URI": "mongodb+srv://x", "PLAIN": "value"})
        self.assertEqual(atlas.load_env_file(self.state / "missing.env"), {})

    def test_uri_prefers_environment_then_file(self):
        (self.state / "mongo.env").write_text("MONGO_URI=file-uri\n")
        with patch.dict("os.environ", {"MONGO_URI": "env-uri"}):
            self.assertEqual(atlas.get_uri(self.state), "env-uri")
        with patch.dict("os.environ", {}, clear=True):
            self.assertEqual(atlas.get_uri(self.state), "file-uri")
            self.assertIsNone(atlas.get_uri(self.state / "empty"))

    def test_publish_replaces_all_journals(self):
        public = self.state / "public"
        public.mkdir()
        for name in atlas.JOURNALS:
            write(public / name, {"name": name})
        client = FakeClient()
        published = atlas.publish(public, client=client)
        self.assertFalse(client.closed)
        self.assertEqual(published, list(atlas.JOURNALS))
        self.assertEqual(set(client.collection.docs), set(atlas.JOURNALS))
        self.assertEqual(client.collection.docs["posts.json"]["data"], {"name": "posts.json"})
        (public / "health.json").unlink()
        self.assertEqual(atlas.publish(public, client=client),
                         [n for n in atlas.JOURNALS if n != "health.json"])

    def test_publish_without_client_uses_configured_uri(self):
        public = self.state / "public"
        public.mkdir()
        write(public / "posts.json", {"posts": []})
        client = FakeClient()
        with patch.dict("os.environ", {"MONGO_URI": "configured-uri"}), \
             patch.object(atlas, "get_client", return_value=client) as get_client:
            published = atlas.publish(public)
        self.assertTrue(client.closed)  # publish owns a client it created
        get_client.assert_called_once_with("configured-uri")
        self.assertEqual(published, ["posts.json"])
        self.assertIn("posts.json", client.collection.docs)

    def test_fetch_round_trip_and_guards(self):
        client = FakeClient()
        client.collection.docs["posts.json"] = {"_id": "posts.json", "data": {"posts": [1]}}
        self.assertEqual(atlas.fetch("posts", client=client), {"posts": [1]})
        self.assertIsNone(atlas.fetch("watch", client=client))
        with self.assertRaises(KeyError):
            atlas.fetch("events", client=client)

    def test_db_name_defaults_and_env_override(self):
        with patch.dict("os.environ", {}, clear=True):
            self.assertEqual(atlas.db_name(), "melbourne_cup_2026")
        with patch.dict("os.environ", {"MONGO_DB": "melbourne_cup_2026"}):
            self.assertEqual(atlas.db_name(), "melbourne_cup_2026")

    def test_api_resolve_statuses(self):
        api = load_api()
        status, body = api.resolve("/api/journal?name=unknown")
        self.assertEqual(status, 400)
        self.assertIn("posts", body["journals"])
        status, body = api.resolve("/api/journal?name=posts", fetch=lambda name: None)
        self.assertEqual(status, 404)
        payload = {"posts": [], "as_of": "2026-12-02T00:00:00+00:00"}
        status, body = api.resolve("/api/journal?name=posts", fetch=lambda name: payload)
        self.assertEqual((status, body), (200, payload))
        def boom(name):
            raise TimeoutError("Atlas unreachable")
        status, body = api.resolve("/api/journal?name=posts", fetch=boom)
        self.assertEqual(status, 503)
        self.assertEqual(body["type"], "TimeoutError")


if __name__ == "__main__":
    unittest.main()
