"""Conservative direct-browser shadow collector. Blocks latch a pause."""
import argparse
import datetime as dt
import fcntl
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import time

from watch import browser_source
from watch.storage import read, write

MIN_INTERVAL = 300


def tick(state, now=None):
    now = now or dt.datetime.now(dt.timezone.utc)
    previous = read(state / "job.json", {})
    if previous.get("paused"):
        return previous
    retry_at = previous.get("next_attempt_at")
    if retry_at and now < dt.datetime.fromisoformat(retry_at):
        return previous
    status = {**previous, "last_attempt_at": now.isoformat(),
              "run_count": previous.get("run_count", 0) + 1,
              "source": browser_source.PROFILE, "status": "error", "paused": False}
    try:
        result = browser_source.fetch()
        status["browser_audit"] = {k: v for k, v in result.items() if k != "statuses"}
        if result["blocked"]:
            status.update({"status": "blocked", "paused": True, "reason": result["reason"]})
        else:
            # Receipt time, not the earlier browser launch time, is first_seen.
            received = dt.datetime.now(dt.timezone.utc)
            path = state / "posts.json"
            archive = read(path, {"posts": []})
            posts = {p["post_id"]: p for p in archive["posts"]}
            incoming = [browser_source.normalise(s) for s in result["statuses"]]
            if not incoming:
                raise ValueError("No dated direct posts")
            for post in incoming:
                posts[post["post_id"]] = {
                    **post, "first_seen_at": posts.get(post["post_id"], {}).get(
                        "first_seen_at", received.isoformat()),
                }
            write(path, {"as_of": received.isoformat(), "source": browser_source.PROFILE,
                         "fetched_count": len(incoming),
                         "posts": sorted(posts.values(), key=lambda p: p["published_at"])})
            status.update({"status": "healthy", "reason": None, "failures": 0,
                           "last_success_at": received.isoformat(), "post_count": len(posts),
                           "latest_post_at": max(p["published_at"] for p in posts.values())})
    except Exception as exc:
        failures = previous.get("failures", 0) + 1
        status.update({"failures": failures, "reason": f"{type(exc).__name__}: {exc}"})
    delay = min(21600, MIN_INTERVAL * 3 ** min(status.get("failures", 0), 4))
    status["next_attempt_at"] = (now + dt.timedelta(seconds=delay)).isoformat()
    write(state / "job.json", status)
    return status


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-dir", type=Path, required=True)
    args = parser.parse_args()
    if not args.state_dir.is_absolute():
        parser.error("Use an absolute state directory")
    state = args.state_dir
    state.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("browser-job")
    logger.setLevel(logging.INFO)
    handler = RotatingFileHandler(state / "job.log", maxBytes=1024 * 1024, backupCount=3)
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logger.addHandler(handler)
    with (state / "job.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            logger.info("Skipped: another browser tick holds the lock")
            return 0
        started = time.monotonic()
        try:
            status = tick(state)
            logger.info("status=%s paused=%s posts=%s elapsed=%.2fs reason=%s",
                        status["status"], status.get("paused", False), status.get("post_count", 0),
                        time.monotonic() - started, status.get("reason"))
            return int(status["status"] != "healthy")
        except Exception:
            logger.exception("Browser tick failed")
            return 1


if __name__ == "__main__":
    raise SystemExit(main())
