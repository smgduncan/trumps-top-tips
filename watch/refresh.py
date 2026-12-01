"""Refresh all live journals, preserving old data on each component failure."""
import datetime as dt

from history import scorecard, smart_money
from watch import collect, desk, health
from watch.storage import read, write


def run(now=None):
    now = now or dt.datetime.now(dt.timezone.utc)
    status = read(health.OUT, {})
    status.update({"as_of": now.isoformat(), "last_attempt_at": now.isoformat(), "errors": [],
                   "run_max_minutes": health.RUN_MAX_MINUTES, "source_max_hours": health.SOURCE_MAX_HOURS})
    try:
        posts = collect.refresh(now=now)
        status.update({"last_success_at": now.isoformat(), "latest_post_at": posts["latest_post_at"],
                       "post_count": len(posts["posts"]), "fetched_count": posts["fetched_count"]})
    except Exception as exc:
        status["errors"].append(f"Post collection failed: {type(exc).__name__}: {exc}")
        posts = read(collect.OUT, {"posts": []})
    try:
        watch = desk.run(posts=posts["posts"], now=now)
        write(desk.OUT, watch)
        status.update({"watch_success_at": now.isoformat(), "signal_count": len(watch["signals"])})
        price_errors = sum(s["status"] == "price_error" for s in watch["signals"])
        status["watch_price_error_count"] = price_errors
        if price_errors:
            status["errors"].append(f"Signal watch has {price_errors} price errors")
    except Exception as exc:
        status["errors"].append(f"Signal watch failed: {type(exc).__name__}: {exc}")
        watch = read(desk.OUT, {"signals": []})
    try:
        smart = smart_money.refresh(posts=posts["posts"], signals=watch["signals"], now=now)
        write(smart_money.OUT, smart)
        status.update({"smart_success_at": now.isoformat(), "smart_live_rows": smart["live_rows"],
                       "smart_price_error_rows": smart["price_error_rows"]})
        if smart["price_error_rows"]:
            status["errors"].append(f"Smart Money has {smart['price_error_rows']} live rows with price errors")
    except Exception as exc:
        status["errors"].append(f"Smart Money failed: {type(exc).__name__}: {exc}")
        smart = read(smart_money.OUT, {"rows": []})
    try:
        card = scorecard.refresh(posts=posts["posts"], signals=watch["signals"],
                                 smart_rows=smart["rows"], now=now)
        write(scorecard.OUT, card)
        status["scorecard_success_at"] = now.isoformat()
    except Exception as exc:
        status["errors"].append(f"Scorecard failed: {type(exc).__name__}: {exc}")
    issues = health.problems(status, now=now)
    status["status"] = "error" if issues else "healthy"
    status["alerts"] = issues
    write(health.OUT, status)
    print(f"Pipeline {status['status']}: {status.get('post_count', 0)} posts, "
          f"{status.get('signal_count', 0)} signals, {status.get('smart_live_rows', 0)} live Smart Money rows")
    for issue in issues:
        print(f"::error::{issue}")
    return status


if __name__ == "__main__":
    # The workflow commits health/error status before failing its final check.
    run()
