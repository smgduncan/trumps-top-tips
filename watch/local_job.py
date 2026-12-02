"""One launchd tick, with isolated journals and no GitHub writes."""
import argparse
import contextlib
import datetime as dt
import fcntl
import io
import logging
import os
from logging.handlers import RotatingFileHandler
from pathlib import Path
import shutil
import time

from history import scorecard, smart_money
from watch import atlas, collect, desk, health, refresh
from watch.storage import read, write

ROOT = Path(__file__).resolve().parent.parent


def configure(state):
    """Keep the existing checkout's journals and curated archive untouched."""
    public = state / "public"
    public.mkdir(parents=True, exist_ok=True)
    for module, name in ((collect, "posts.json"), (desk, "watch.json"),
                         (smart_money, "smart.json"), (scorecard, "scorecard.json"),
                         (health, "health.json")):
        target = public / name
        seed = ROOT / "public" / name
        if not target.exists() and seed.exists():
            shutil.copyfile(seed, target)
        module.OUT = target


def tick(state, analysis_seconds=900, now=None):
    now = now or dt.datetime.now(dt.timezone.utc)
    status_path = state / "job.json"
    previous = read(status_path, {})
    status = {**previous, "last_attempt_at": now.isoformat(),
              "run_count": previous.get("run_count", 0) + 1, "errors": []}
    last = previous.get("analysis_attempt_at")
    due = not last or (now - dt.datetime.fromisoformat(last)).total_seconds() >= analysis_seconds
    try:
        if due:
            status["analysis_attempt_at"] = now.isoformat()
            pipeline = refresh.run(now=now)
            status["errors"] = pipeline["alerts"]
            if pipeline.get("last_success_at") == now.isoformat():
                status["collection_success_at"] = now.isoformat()
            if pipeline["status"] == "healthy":
                status["analysis_success_at"] = now.isoformat()
        else:
            posts = collect.refresh(now=now)
            pipeline = read(health.OUT, {})
            pipeline.update({"as_of": now.isoformat(), "last_attempt_at": now.isoformat(),
                             "last_success_at": now.isoformat(),
                             "latest_post_at": posts["latest_post_at"],
                             "post_count": len(posts["posts"]), "fetched_count": posts["fetched_count"]})
            pipeline["errors"] = [e for e in pipeline.get("errors", [])
                                  if not e.startswith("Post collection failed:")]
            pipeline["alerts"] = health.problems(pipeline, now=now)
            pipeline["status"] = "error" if pipeline["alerts"] else "healthy"
            write(health.OUT, pipeline)
            status["collection_success_at"] = now.isoformat()
            status["errors"] = pipeline["alerts"]
        status["post_count"] = pipeline.get("post_count", 0)
        status["latest_post_at"] = pipeline.get("latest_post_at")
    except Exception as exc:
        status["errors"].append(f"{type(exc).__name__}: {exc}")
    # Publishing to Atlas feeds the live dashboard; a publish failure must not
    # mark collection unhealthy or stop local journaling.
    uri = atlas.get_uri(state)
    if uri:
        try:
            atlas.publish(state / "public", uri=uri)
            status["published_at"] = now.isoformat()
            status.pop("publish_error", None)
        except Exception as exc:
            status["publish_error"] = f"{type(exc).__name__}: {exc}"
    status["status"] = "error" if status["errors"] else "healthy"
    write(status_path, status)
    return status


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-dir", type=Path, required=True)
    parser.add_argument("--analysis-seconds", type=int, default=900)
    args = parser.parse_args()
    if not args.state_dir.is_absolute() or args.analysis_seconds < 60:
        parser.error("Use an absolute state directory and analysis interval >= 60 seconds")
    state = args.state_dir
    state.mkdir(parents=True, exist_ok=True)
    # Real environment variables win; the 0600 mongo.env fills in the rest.
    for key, value in atlas.load_env_file(state / "mongo.env").items():
        os.environ.setdefault(key, value)
    logger = logging.getLogger("local-job")
    logger.setLevel(logging.INFO)
    handler = RotatingFileHandler(state / "job.log", maxBytes=1024 * 1024, backupCount=3)
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logger.addHandler(handler)
    # Kernel releases the lock even after a crash; a second invocation cannot
    # race atomic journal writes or overwrite a recorded first-seen time.
    with (state / "job.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            logger.info("Skipped: another tick holds the lock")
            return 0
        started = time.monotonic()
        output = io.StringIO()
        try:
            configure(state)
            with contextlib.redirect_stdout(output):
                status = tick(state, args.analysis_seconds)
            logger.info("status=%s posts=%s elapsed=%.2fs %s", status["status"],
                        status.get("post_count", 0), time.monotonic() - started,
                        "; ".join(status["errors"]) or "OK")
            if status.get("publish_error"):
                logger.warning("Atlas publish failed: %s", status["publish_error"])
            if output.getvalue():
                logger.info("%s", output.getvalue().strip())
            return int(status["status"] != "healthy")
        except Exception:
            logger.exception("Tick failed")
            return 1


if __name__ == "__main__":
    raise SystemExit(main())
