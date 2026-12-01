#!/usr/bin/env python3
"""Public pre-statement activity, including newly collected company mentions.

Bars are time-bounded proxies, not order flow or evidence of trader identity.
Unavailable five-minute history is never replaced by an hourly "five-minute"
measurement. Successful measurements survive later provider failures.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import urllib.parse
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from history.backfill import CHART, NY, fetch_bars
from watch.desk import fetch, matched_targets
from watch.storage import read, write

ROOT = Path(__file__).resolve().parent.parent
EVENTS = ROOT / "public" / "events.json"
OUT = ROOT / "public" / "smart.json"
SYMBOL_MAP = {"SPX": "^GSPC", "NDX": "^NDX"}
FX_SYMBOLS = {"AUD": "AUDUSD=X", "GBP": "GBPUSD=X"}


def intraday(symbol: str, interval: str, period: str) -> list[dict]:
    url = f"{CHART}{urllib.parse.quote(symbol)}?range={period}&interval={interval}"
    result = json.loads(fetch(url))["chart"]["result"][0]
    q = result["indicators"]["quote"][0]
    minutes = 5 if interval == "5m" else 60
    return sorted([
        {"t": dt.datetime.fromtimestamp(t, dt.timezone.utc),
         "open": float(o) if o is not None else float(c),
         "close": float(c), "volume": int(v or 0), "minutes": minutes}
        for t, o, c, v in zip(result.get("timestamp", []), q["open"], q["close"], q["volume"])
        if c is not None
    ], key=lambda b: b["t"])


def published(moment: str) -> tuple[dt.datetime, bool]:
    d = dt.datetime.fromisoformat(moment.replace("Z", "+00:00"))
    if d.time() == dt.time(0, 0):
        # Date-only curated records use 09:30 New York, including DST.
        return dt.datetime.combine(d.date(), dt.time(9, 30), NY).astimezone(dt.timezone.utc), True
    return d.astimezone(dt.timezone.utc), False


def end(bar: dict) -> dt.datetime:
    return bar["t"] + dt.timedelta(minutes=bar.get("minutes", 5))


def window(bars: list[dict], at: dt.datetime, minutes: int) -> list[dict]:
    # Completed bars ending inside the window; publication is rarely bar-aligned.
    start = at - dt.timedelta(minutes=minutes)
    return [b for b in bars if start < end(b) <= at]


def volume_before(bars: list[dict], at: dt.datetime, minutes: int) -> int | None:
    values = window(bars, at, minutes)
    return sum(b["volume"] for b in values) if values else None


def price_before(bars: list[dict], at: dt.datetime) -> float | None:
    prior = [b for b in bars if end(b) <= at]
    if not prior:
        return None
    last = prior[-1]
    return last["close"] if at - end(last) < dt.timedelta(minutes=last.get("minutes", 5)) else None


def price_after(bars: list[dict], at: dt.datetime) -> float | None:
    later = [b for b in bars if b["t"] >= at]
    return later[0]["close"] if later else None


def up_share(bars: list[dict], at: dt.datetime, minutes: int) -> float | None:
    values = window(bars, at, minutes)
    total = sum(b["volume"] for b in values)
    if not total:
        return None
    return round(100 * sum(b["volume"] for b in values if b["close"] > b["open"]) / total, 1)


def _daily_volume(symbol: str, day: dt.date, daily=None) -> int | None:
    start = int(dt.datetime.combine(day - dt.timedelta(days=10), dt.time(), NY).timestamp())
    finish = int(dt.datetime.combine(day + dt.timedelta(days=1), dt.time(), NY).timestamp())
    url = f"{CHART}{urllib.parse.quote(symbol)}?period1={start}&period2={finish}&interval=1d"
    result = json.loads(fetch(url))["chart"]["result"][0]
    pairs = [(dt.datetime.fromtimestamp(t, NY).date(), int(v or 0))
             for t, v in zip(result.get("timestamp", []), result["indicators"]["quote"][0]["volume"])
             if v is not None]
    prior = [v for d, v in pairs if d < day]
    return prior[-1] if prior else None


def live_events(posts: list[dict], signals: list[dict]) -> dict:
    """Company mentions qualify even when the sentiment filter is neutral."""
    observed = {(s["post_id"], s["asset"]): s for s in signals}
    statements, reactions = [], []
    for post in posts:
        targets = matched_targets(post["text"])
        if not targets:
            continue
        statement_id = f'live:{post["post_id"]}'
        statements.append({"statement_id": statement_id, "headline": post["text"][:240],
                           "stated_at": post["published_at"], "exact_time": True,
                           "first_seen_at": post["first_seen_at"]})
        for target in targets:
            signal = observed.get((post["post_id"], target["asset"]), {})
            entry = signal.get("entry_price")
            close = signal.get("close_price")
            if close is None and entry is not None and signal.get("close_return_pct") is not None:
                close = entry * (1 + signal["close_return_pct"] / 100)
            reactions.append({
                "statement_id": statement_id, "reaction_id": f'{statement_id}:{target["asset"]}',
                "asset": target["asset"], "entry_price": entry, "exit_price": close,
                "source_url": post["url"], "origin": "live",
                "entry_target": signal.get("entry_target"),
                "exit_basis": "completed entry-session close" if close is not None else None,
            })
    return {"statements": statements, "reactions": reactions}


def build_rows(events: dict, intra=None, daily=None, now=None) -> list[dict]:
    intra = intra or intraday
    daily = daily or fetch_bars
    now = now or dt.datetime.now(dt.timezone.utc)
    statements = {s["statement_id"]: s for s in events["statements"]}
    grouped = {}
    for reaction in events["reactions"]:
        key = (reaction["statement_id"], reaction["asset"])
        current = grouped.get(key)
        if current is None or (reaction.get("exit_price") is not None and current.get("exit_price") is None):
            grouped[key] = reaction

    # Cache successes and failures within this refresh, never between runs.
    cache = {}
    def get(key, callback, errors):
        if key not in cache:
            try:
                cache[key] = (callback(), None)
            except Exception as exc:
                cache[key] = ([], f"{key[0]}: {type(exc).__name__}: {exc}")
        value, error = cache[key]
        if error:
            errors.append(error)
        return value

    rows = []
    for reaction in grouped.values():
        statement = statements[reaction["statement_id"]]
        at, estimated = published(statement["stated_at"])
        if statement.get("exact_time"):
            at = dt.datetime.fromisoformat(statement["stated_at"].replace("Z", "+00:00"))
            estimated = False
        if at > now:
            continue
        asset = reaction["asset"]
        symbol = SYMBOL_MAP.get(asset, asset)
        day = at.astimezone(NY).date()
        age = now - at
        errors = []
        m5 = get((symbol, "5m", "60d"), lambda: intra(symbol, "5m", "60d"), errors) if age.days <= 55 else []
        h1 = get((symbol, "1h", "730d"), lambda: intra(symbol, "1h", "730d"), errors) if not m5 and age.days <= 700 else []
        m5 = [{**b, "minutes": 5} for b in m5 if b["t"] + dt.timedelta(minutes=5) <= now]
        h1 = [{**b, "minutes": 60} for b in h1 if b["t"] + dt.timedelta(hours=1) <= now]
        d1 = get((symbol, "daily", day),
                 lambda: daily(symbol, dt.datetime.combine(day - dt.timedelta(days=10), dt.time(), NY),
                               dt.datetime.combine(day + dt.timedelta(days=4), dt.time(), NY)), errors)
        prior = [(d, c) for d, c in d1 if d < day]
        prior_volume = get((symbol, "volume", day), lambda: _daily_volume(symbol, day, daily), errors)
        prior_volume = prior_volume or None
        v5 = volume_before(m5, at, 5)
        v60 = volume_before(m5 or h1, at, 60)
        p5 = price_before(m5, at)
        start5 = price_before(m5, at - dt.timedelta(minutes=5))
        p60 = price_before(m5 or h1, at - dt.timedelta(hours=1))
        latest_before = price_before(m5 or h1, at)
        pprev = prior[-1][1] if prior else None
        target = dt.datetime.fromisoformat(reaction["entry_target"]) if reaction.get("entry_target") else at + dt.timedelta(minutes=5)
        after = reaction.get("entry_price")
        if after is None:
            after = price_after(m5, target)
        exit_price = reaction.get("exit_price")
        exit_basis = reaction.get("exit_basis")
        if exit_price is None and reaction.get("window_end"):
            end_day = dt.datetime.fromisoformat(reaction["window_end"].replace("Z", "+00:00")).date()
            values = [c for d, c in d1 if d <= end_day
                      and dt.datetime.combine(d, dt.time(16), NY) <= now]
            exit_price = values[-1] if values else None
            exit_basis = "curated window daily close" if values else None
        if exit_price is None and reaction.get("origin") == "live" and after is not None:
            after_bars = [b for b in m5 if b["t"] >= target]
            entry_day = after_bars[0]["t"].astimezone(NY).date() if after_bars else target.astimezone(NY).date()
            values = [c for d, c in d1 if d == entry_day
                      and dt.datetime.combine(d, dt.time(16), NY) <= now]
            exit_price = values[-1] if values else None
            exit_basis = "completed entry-session close" if values else None

        def value(price):
            return round(1000 * exit_price / price) if price and exit_price else None
        def short(price):
            return round(1000 * (1 - exit_price / price)) if price and exit_price else None
        ratio5 = round(v5 / (prior_volume / 78), 2) if v5 is not None and prior_volume else None
        ratio60 = round(v60 / (prior_volume / 6.5), 2) if v60 is not None and prior_volume else None
        score = None
        if ratio5 is not None or ratio60 is not None:
            score = min(100, round(max(0, ((ratio5 if ratio5 is not None else 1) - 1) * 12)
                                   + max(0, ((ratio60 if ratio60 is not None else 1) - 1) * 8)))
        row = {
            "statement_id": reaction["statement_id"], "reaction_id": reaction["reaction_id"],
            "headline": statement.get("headline", ""), "asset": asset,
            "published_at": statement["stated_at"], "time_estimated": estimated,
            "first_seen_at": statement.get("first_seen_at"), "origin": reaction.get("origin", "archive"),
            "pre_5m_volume": v5, "pre_1h_volume": v60, "prior_day_volume": prior_volume,
            "pre_5m_vs_typical": ratio5, "pre_1h_vs_typical": ratio60,
            "pre_5m_move_pct": round((p5 / start5 - 1) * 100, 3) if p5 and start5 else None,
            "pre_1h_move_pct": round((latest_before / p60 - 1) * 100, 3) if latest_before and p60 else None,
            "pre_1h_up_volume_share": up_share(m5 or h1, at, 60),
            "price_t5": p5, "price_t60": p60, "price_prev_close": pprev,
            "price_after": after, "exit_price": exit_price, "exit_basis": exit_basis,
            "buy_1000_before": value(p5), "buy_1000_after": value(after),
            "short_1000_before": short(p5), "short_1000_after": short(after),
            "smart_score": score, "source_url": reaction.get("source_url", ""),
            "intraday_resolution": "5m" if m5 else "1h" if h1 else None,
        }
        for code, pair in FX_SYMBOLS.items():
            series = get((pair, "5m", "60d"), lambda p=pair: intra(p, "5m", "60d"), errors) if age.days <= 55 else []
            series = [{**b, "minutes": 5} for b in series if b["t"] + dt.timedelta(minutes=5) <= now]
            before_rate = price_before(series, at)
            after_rate = price_after(series, at + dt.timedelta(minutes=5))
            prefix = "aud" if code == "AUD" else "gbp"
            row.update({
                f"{prefix}usd_before": before_rate, f"{prefix}usd_after": after_rate,
                f"{prefix}usd_move_pct": round((after_rate / before_rate - 1) * 100, 3) if before_rate and after_rate else None,
                f"{prefix}1000_to_usd_before": round(1000 * before_rate) if before_rate else None,
                f"{prefix}1000_to_usd_after": round(1000 * after_rate) if after_rate else None,
            })
        row["errors"] = sorted(set(errors))
        row["data_status"] = "price_error" if errors and not m5 and not h1 else (
            "partial" if errors else "complete" if v5 is not None and after is not None and exit_price is not None else "partial")
        row["note"] = "Public volume/price before a post. Not evidence of who traded or why."
        if not m5:
            row["note"] += " Five-minute history unavailable; five-minute fields are blank."
        if estimated:
            row["note"] += " Publication time is a 09:30 New York proxy."
        rows.append(row)
    return rows


def refresh(posts=None, signals=None, now=None, refresh_archive=False):
    now = now or dt.datetime.now(dt.timezone.utc)
    existing = read(OUT, {"rows": []})
    prior = {r["reaction_id"]: r for r in existing["rows"]}
    archive = [r for r in existing["rows"] if r.get("origin", "archive") == "archive"]
    if refresh_archive or not archive:
        archive = build_rows(read(EVENTS, {"statements": [], "reactions": []}), now=now)
    if posts is None:
        posts = read(ROOT / "public" / "posts.json", {"posts": []})["posts"]
    if signals is None:
        signals = read(ROOT / "public" / "watch.json", {"signals": []})["signals"]
    live = build_rows(live_events(posts, signals), now=now)
    rows = archive + live
    for row in rows:
        old = prior.get(row["reaction_id"])
        if old and row.get("origin") == "live":
            # A provider outage/rolling retention must not erase prior measurements.
            for key, value in old.items():
                if value is not None and key not in ("errors", "data_status", "note",
                                                    "intraday_resolution"):
                    row[key] = value
            # Compute newly available outcomes from the preserved entry prices.
            if row.get("exit_price"):
                for suffix, price_key in (("before", "price_t5"), ("after", "price_after")):
                    price = row.get(price_key)
                    if price:
                        row[f"buy_1000_{suffix}"] = round(1000 * row["exit_price"] / price)
                        row[f"short_1000_{suffix}"] = round(1000 * (1 - row["exit_price"] / price))
    return {
        "as_of": now.isoformat(),
        "method": "Completed Yahoo bars; live company mentions plus preserved curated archive; no trader identity",
        "live_rows": len(live), "archive_rows": len(archive),
        "price_error_rows": sum(r.get("data_status") == "price_error" for r in live),
        "rows": sorted(rows, key=lambda r: r["published_at"], reverse=True),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--refresh-archive", action="store_true", help="Recompute curated rows explicitly")
    args = ap.parse_args()
    result = refresh(refresh_archive=args.refresh_archive)
    if args.dry_run:
        print(json.dumps(result, indent=2)[:5000])
    else:
        write(OUT, result)
        print(f"wrote {OUT}: {len(result['rows'])} rows, {result['live_rows']} live")


if __name__ == "__main__":
    main()
