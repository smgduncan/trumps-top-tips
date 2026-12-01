"""Independent freshness check for the scheduler and dashboard."""
import argparse
import datetime as dt
from pathlib import Path

from watch.storage import read

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "public" / "health.json"
RUN_MAX_MINUTES = 120
SOURCE_MAX_HOURS = 72


def age_minutes(value, now):
    if not value:
        return None
    return (now - dt.datetime.fromisoformat(value.replace("Z", "+00:00"))).total_seconds() / 60


def problems(data, now=None):
    now = now or dt.datetime.now(dt.timezone.utc)
    issues = []
    for key, label in (("last_success_at", "Post collection"),
                       ("watch_success_at", "Signal watch"),
                       ("smart_success_at", "Smart Money")):
        age = age_minutes(data.get(key), now)
        if age is None or age > RUN_MAX_MINUTES:
            issues.append(f"{label} has not succeeded in the last {RUN_MAX_MINUTES} minutes")
    source_age = age_minutes(data.get("latest_post_at"), now)
    if source_age is None or source_age > SOURCE_MAX_HOURS * 60:
        issues.append(f"Archive has no post within {SOURCE_MAX_HOURS} hours; publication lag or a quiet account is possible")
    issues.extend(data.get("errors", []))
    return issues


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="Exit nonzero if the pipeline is unhealthy")
    args = ap.parse_args()
    data = read(OUT, {})
    issues = problems(data)
    for issue in issues:
        print(f"::error::{issue}")
    if not issues:
        print(f"Healthy: collection, watch and Smart Money refreshed at {data['last_success_at']}")
    if args.check and issues:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
