#!/usr/bin/env python3
"""Thesis scorecard: could a member of the public monetise Trump's posts?

Every figure is computed from the live journals. Stats use independent entry
events (several posts sharing one asset and entry time count once), and the
curated archive is reported separately because it was picked with hindsight.
"""
from __future__ import annotations

import datetime as dt
import statistics
from pathlib import Path

from history import backfill
from watch import desk
from watch.storage import read

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "public" / "scorecard.json"
# Assumed round trip (spread + slippage + fees) for liquid US large caps.
COST_BPS = 10
MIN_EVENTS = 20
MEANINGFUL_MOVE_PCT = 0.5


def summarise(values: list[float], cost_pct: float = 0.0) -> dict:
    n = len(values)
    out = {"n": n, "mean_pct": None, "median_pct": None, "hit_rate_pct": None,
           "net_mean_pct": None, "t_stat": None, "verdict": "No completed observations yet"}
    if not n:
        return out
    mean = statistics.fmean(values)
    out.update({"mean_pct": round(mean, 3), "median_pct": round(statistics.median(values), 3),
                "hit_rate_pct": round(100 * sum(v > 0 for v in values) / n, 1),
                "net_mean_pct": round(mean - cost_pct, 3)})
    if n >= 3:
        sd = statistics.stdev(values)
        out["t_stat"] = round(mean / (sd / n ** 0.5), 2) if sd else None
    if n < MIN_EVENTS:
        out["verdict"] = f"Insufficient sample: {n} of {MIN_EVENTS} independent events"
    elif out["t_stat"] is not None and out["t_stat"] >= 2 and out["net_mean_pct"] > 0:
        out["verdict"] = "Positive after costs and statistically distinguishable from zero"
    elif out["net_mean_pct"] > 0:
        out["verdict"] = "Positive after costs, but not distinguishable from noise"
    else:
        out["verdict"] = "No edge after costs"
    return out


def independent(signals: list[dict], key: str) -> list[float]:
    """Direction-adjusted value per independent entry event."""
    groups: dict[tuple, list[float]] = {}
    for s in signals:
        value = s.get(key)
        if value is None:
            continue
        sign = -1 if s.get("direction") == "avoid" else 1
        event = (s["asset"], s.get("entry_at") or s.get("entry_target"))
        groups.setdefault(event, []).append(sign * value)
    return [statistics.fmean(v) for v in groups.values()]


def signal_edge(signals: list[dict]) -> dict:
    cost = COST_BPS / 100
    result = {"signals": len(signals),
              "by_direction": {d: sum(s.get("direction") == d for s in signals) for d in ("buy", "avoid")}}
    for horizon in ("close", "t2"):
        raw = independent(signals, f"{horizon}_return_pct")
        excess = independent(signals, f"excess_{horizon}_pct")
        result[horizon] = {"raw": summarise(raw, cost), "vs_sector": summarise(excess, cost),
                           # Largest round-trip cost the average raw trade survives.
                           "break_even_cost_bps": round(statistics.fmean(raw) * 100) if raw else None}
    return result


def priced_in(rows: list[dict]) -> dict:
    """How much of each post-to-close move was gone before a t+5m entry."""
    gaps, available = [], []
    for r in rows:
        before, after, exit_ = r.get("price_t5"), r.get("price_after"), r.get("exit_price")
        if not (before and after and exit_):
            continue
        total = exit_ / before - 1
        if abs(total) * 100 < MEANINGFUL_MOVE_PCT:
            continue
        sign = 1 if total > 0 else -1
        gaps.append(sign * (after / before - 1) * 100)
        available.append((exit_ - after) / (exit_ - before) * 100)
    return {"n": len(gaps),
            "median_entry_gap_pct": round(statistics.median(gaps), 3) if gaps else None,
            "median_move_left_pct": round(statistics.median(available), 1) if available else None,
            "min_move_pct": MEANINGFUL_MOVE_PCT}


def unusual_volume(rows: list[dict]) -> dict:
    ratios = [r["pre_1h_vs_typical"] for r in rows if r.get("pre_1h_vs_typical") is not None]
    return {"n": len(ratios),
            "median_pre_1h_ratio": round(statistics.median(ratios), 2) if ratios else None,
            "share_above_2x_pct": round(100 * sum(x > 2 for x in ratios) / len(ratios), 1) if ratios else None}


def latency(posts: list[dict]) -> dict:
    """Publication-to-collection delay, excluding the initial archive backfill."""
    if not posts:
        return {"n": 0}
    backfill_at = min(p["first_seen_at"] for p in posts)
    delays = sorted(
        (dt.datetime.fromisoformat(p["first_seen_at"]) - dt.datetime.fromisoformat(p["published_at"])).total_seconds() / 60
        for p in posts if p["first_seen_at"] != backfill_at)
    if not delays:
        return {"n": 0, "note": "Only backfilled posts so far; delays need new posts"}
    return {"n": len(delays), "median_minutes": round(statistics.median(delays), 1),
            "p90_minutes": round(delays[min(len(delays) - 1, int(0.9 * len(delays)))], 1),
            "within_15_minutes_pct": round(100 * sum(d <= 15 for d in delays) / len(delays), 1)}


def opportunity(posts: list[dict], signals: list[dict], now: dt.datetime, days: int = 7) -> dict:
    since = now - dt.timedelta(days=days)
    recent = [p for p in posts if dt.datetime.fromisoformat(p["published_at"]) >= since]
    mentions = [p for p in recent if desk.matched_targets(p["text"])]
    in_session = [p for p in mentions if desk.is_rth(dt.datetime.fromisoformat(p["published_at"]))]
    new_signals = [s for s in signals if dt.datetime.fromisoformat(s["published_at"]) >= since]
    return {"days": days, "posts": len(recent), "posts_per_day": round(len(recent) / days, 1),
            "company_mentions": len(mentions), "mentions_in_session": len(in_session),
            "signals": len(new_signals)}


def curated(history_rows: list[dict]) -> dict:
    return {**summarise([r["excess_return_pct"] for r in history_rows
                         if r.get("excess_return_pct") is not None and not r.get("data_mismatch")],
                         COST_BPS / 100),
            "caveat": "Hand-picked famous examples: survivorship and hindsight bias, not a test"}


def build(posts: list[dict], signals: list[dict], smart_rows: list[dict],
          history_rows: list[dict], now: dt.datetime | None = None) -> dict:
    now = now or dt.datetime.now(dt.timezone.utc)
    live = [r for r in smart_rows if r.get("origin") == "live"]
    return {
        "as_of": now.isoformat(), "cost_bps": COST_BPS, "min_events": MIN_EVENTS,
        "signal_edge": signal_edge(signals),
        "priced_in": {"live": priced_in(live), "all": priced_in(smart_rows)},
        "unusual_volume": {"live": unusual_volume(live), "all": unusual_volume(smart_rows)},
        "latency": latency(posts),
        "opportunity": opportunity(posts, signals, now),
        "curated_archive": curated(history_rows),
    }


def refresh(posts=None, signals=None, smart_rows=None, now=None) -> dict:
    public = ROOT / "public"
    posts = posts if posts is not None else read(public / "posts.json", {"posts": []})["posts"]
    signals = signals if signals is not None else read(desk.OUT, {"signals": []})["signals"]
    smart_rows = smart_rows if smart_rows is not None else read(public / "smart.json", {"rows": []})["rows"]
    return build(posts, signals, smart_rows, read(backfill.OUT, {"rows": []})["rows"], now)
