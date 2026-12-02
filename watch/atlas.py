"""Publish and serve the live JSON journals via the shared Atlas cluster."""
import datetime as dt
import json
import os
from pathlib import Path

COLLECTION = "trumps_journals"
JOURNALS = ("posts.json", "watch.json", "smart.json", "scorecard.json", "health.json")
NAMES = {name.removesuffix(".json") for name in JOURNALS}


def db_name():
    return os.environ.get("MONGO_DB", "melbourne_cup_2026")


def load_env_file(path):
    """Parse KEY=VALUE lines (quotes optional) from a chmod-600 env file."""
    values = {}
    path = Path(path)
    if not path.exists():
        return values
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def get_uri(state=None):
    """Environment wins; otherwise the home server's local mongo.env file."""
    if os.environ.get("MONGO_URI"):
        return os.environ["MONGO_URI"]
    if state is not None:
        return load_env_file(Path(state) / "mongo.env").get("MONGO_URI")
    return None


def get_client(uri):
    if not uri:
        raise ValueError("MONGO_URI is not configured")
    from pymongo import MongoClient  # optional dependency, needed only here
    return MongoClient(uri, serverSelectionTimeoutMS=10000)


def publish(public_dir, uri=None, client=None, now=None):
    """Replace each journal document; the local JSON files stay canonical."""
    now = now or dt.datetime.now(dt.timezone.utc)
    own = client is None
    client = client or get_client(uri or get_uri())
    try:
        collection = client[db_name()][COLLECTION]
        published = []
        for name in JOURNALS:
            path = Path(public_dir) / name
            if not path.exists():
                continue
            data = json.loads(path.read_text())
            collection.replace_one({"_id": name}, {"_id": name, "data": data,
                                   "updated_at": now.isoformat()}, upsert=True)
            published.append(name)
        return published
    finally:
        if own:
            client.close()


def fetch(name, uri=None, client=None):
    """One journal payload for the API, or None if never published."""
    if name not in NAMES:
        raise KeyError(name)
    own = client is None
    client = client or get_client(uri or get_uri())
    try:
        doc = client[db_name()][COLLECTION].find_one({"_id": f"{name}.json"})
        return doc["data"] if doc else None
    finally:
        if own:
            client.close()
