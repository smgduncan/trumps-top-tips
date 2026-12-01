# Trump's Top Tips

A public research ledger asking one narrow question: **after a Donald Trump
statement becomes public, is there still a measurable market reaction?** It
does not claim to know what he or his circle traded first, and it is not
investment advice.

The site is a dependency-free static dashboard (`public/`). It reads JSON
journals and works on Vercel with `outputDirectory: public`.

## What is here

- `public/events.json` — the curated archive: 13 statements, 30 reactions, each
  with a source URL. Mirrors the local ClickHouse `market` database on m1pro.
- `public/watch.json` — the **observation desk** journal written by
  `watch/desk.py`. Paper observations only; no orders are placed.
- `public/history.json` — price-linked backfill written by
  `history/backfill.py`: daily closes for the asset versus a sector ETF over
  each curated window.
- `public/podium.svg`, `public/loupe.svg` — original cartoon illustrations.
- The site shows a "$1k" column: what a $1,000 notional entry at the recorded
  proxy price would be worth at the measured close/T+2 mark, and (in the
  history feed) at the latest daily close when the backfill ran. These are
  illustrations from closing prices, not statements about a real fill.
- `public/posts.json` — persistent archive of all dated RSS posts, including
  neutral and unrelated posts. First collection times are retained.
- `public/smart.json` — pre-statement volume/price measurements for new company
  mentions, plus preserved curated historical rows.
- `public/health.json` — last collection/processing success, latest source post,
  and feed/price failures. The dashboard checks age against the current clock.
- `.github/workflows/watch.yml` — scheduled collection and live Smart Money
  refresh every 15 minutes, all day, including weekends.
- `.github/workflows/health.yml` — independent hourly freshness check.

## Next step 1 — scheduled paper watch

Feed: `https://trumpstruth.org/feed`, an independent archive of public Truth
Social posts. Truth Social's own Mastodon-style endpoints were returning 403
from the build machine during testing, and there is no supported public API;
the archive has unknown publication lag. That lag is a limitation, not a
signal.

Rule, fixed in code:

1. A post must be at least five minutes old and must name a tracked company.
2. Entry is the first 5-minute bar at/after publication + 5 minutes, or the
   next US regular-hours open if the post arrived outside the session.
3. The signal, thesis and entry basis are written before close and T+2 marks
   are calculated. Marks use daily closes and a sector ETF benchmark.
4. Completed marks are never replaced by a later pending re-fetch.
5. The workflow commits only `posts.json`, `watch.json`, `smart.json` and
   `health.json`. It never changes the curated `events.json` or `history.json`.
6. All fetched posts are retained, rather than just the first 40 feed entries.
   Pending observations retry even after leaving the RSS window. Completed
   observations and recorded entry prices are preserved.
7. Company matching uses whole names/phrases: "intelligence" is not Intel.
   The two legacy false Intel signals remain auditable in `rejected_signals`
   in `watch.json`, but are excluded from active observations.

Run locally:

```bash
python3 -m unittest discover -s watch -p 'test_*.py'
python3 watch/desk.py --dry-run   # fetch and print, no write
python3 watch/desk.py             # write public/watch.json
python3 -m watch.refresh          # collect + watch + Smart Money + health
python3 -m watch.health --check   # independent freshness validation
```

## Smart Money refresh

Newly archived posts with explicit tracked-company mentions feed Smart Money
even if the sentiment rule produces no signal. Multiple companies produce
separate rows. Completed five-minute bars measure the pre-five-minute and
pre-hour windows; unavailable five-minute history stays blank, never silently
falls back to an hourly "five-minute" figure. Daily closes are not considered
complete before 16:00 New York time (conservative on early-close days).

The live before/after illustrations use the completed entry-session close.
Before-publication prices are research comparisons, not executable signals.
Late collection is visible through each post's `first_seen_at`; the archive
does not guarantee contemporaneous receipt. Five-minute data normally covers
about 55 days. Successful live measurements survive later retention expiry or
provider outages, and missing prices/outcomes retry on subsequent runs.

Curated rows remain historical snapshots, not a live price feed. Recompute
them explicitly if needed:

```bash
python3 history/smart_money.py --dry-run
python3 history/smart_money.py --refresh-archive
python3 -m unittest discover -s history -p 'test_*.py'
node --test test.mjs
```

## Scheduling and alerts

Collection is requested at UTC minutes 7, 22, 37 and 52, every day. GitHub
Actions can delay or drop scheduled runs; this is not a 15-minute SLA.
The independent hourly check fails if collection, watch or Smart Money has
not succeeded for **120 minutes**, the newest archived post is older than
**72 hours**, or a feed/price error was recorded. Quiet periods or archive
publication lag can trigger the source-age warning.

Error details are committed before the workflow fails its final health check.
The dashboard polls JSON every minute and shows stale warnings even when no
new deployment happens. Failed Actions runs provide GitHub's normal workflow
failure notifications, subject to your account's notification preferences.
There are no Slack, email, or trading actions.

## Historical price backfill

```bash
python3 -m unittest discover -s history -p 'test_*.py'
python3 history/backfill.py
```

`history/backfill.py` fetches daily closes from Yahoo's public chart endpoint:
`https://query1.finance.yahoo.com/v8/finance/chart/<SYMBOL>?period1=...&period2=...&interval=1d`.
Baseline is the last close on or before the window start; end is the last
close on or before the window end. This handles weekends and holidays without
inventing an intraday fill. Rows where the Yahoo close series differs from the
curated reported move by more than 2 percentage points are flagged `⚠` and
`data_mismatch: true` — they are not silently reconciled.

## Caveats

- Daily closes are a proxy, not proof that a trade was available at that price.
- Sector ETF benchmarks (SOXX, XLY, ITA, XLK, MSOS, SPY) are comparators, not
  tradable recommendations.
- A reported move can include price discovery before the post. Several archive
  examples reversed within a day or two.
- The GitHub Actions job is a research experiment, not a trading bot: no
  brokerage keys, no real orders, no position sizing.

## Deployment

Vercel project is connected to this repository with `outputDirectory: public`.
Pushes to `main` build the static site. The local home-automation dashboard
still has its own `/trumps-top-tips` page, but this repository is the canonical
public version.

## Thesis scorecard

`history/scorecard.py` writes `public/scorecard.json` on every refresh and the
dashboard shows it as section 05. It asks whether someone who reads a post and
trades five minutes later could make money:

- **Signal edge:** mean, median, hit rate, mean after an assumed 10 bp round
  trip, t-stat and break-even cost, for entry to same-day close and to T+2,
  raw and versus the sector ETF. Signals sharing an asset and entry time count
  as one event; "avoid" is scored as a short. No verdict below 20 events.
- **Already priced in:** for moves of at least 0.5%, the adverse gap between
  the last bar before the post and the t+5m entry, and the share of the move to
  the close still available.
- **Unusual pre-post volume:** median pre-hour volume ratio and share above 2×.
- **Collection delay:** publication to first collection, excluding the initial
  backfill. This is bounded below by the 15-minute poll.
- **Opportunity rate:** posts per day, tracked-company mentions, mentions in US
  regular hours, and signals, over the last 7 days.
- **Curated archive** is shown separately: it was hand-picked with hindsight.
