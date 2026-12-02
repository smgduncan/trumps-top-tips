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
- `watch/local_job.py` + `ops/install_launchd.py` — the live collector: a
  launchd job on the M1Pro home server (see "Live collector" below).
- `watch/atlas.py` + `api/journal.py` — journal publishing to MongoDB Atlas
  and the Vercel function that serves them to the dashboard.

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
5. The collector publishes five live journals to Atlas. It never changes
   the curated `events.json` or `history.json`.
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

Collection runs on the always-on M1Pro home server as a user LaunchAgent
(`com.trumpstoptips.prototype`): RSS collection every **60 seconds**, full
price analysis every **900 seconds**, all day. A kernel file lock prevents
overlapping runs; logs rotate at 1 MiB. After every tick the job publishes
the five journals to MongoDB Atlas; a publish failure is recorded in
`job.json`/`job.log` without affecting collection.

The dashboard polls `/api/journal?name=...` every minute and shows a stale
banner (wall-clock based) when the newest health journal is old, which is how
a sleeping or offline home server becomes visible. There are no GitHub
Actions runners and no Slack, email, or trading actions.

## Live collector (M1Pro launchd + MongoDB Atlas)

The live collector runs on the always-on M1Pro home server. It collects the
RSS source every **60 seconds** and runs the full price analysis every
**900 seconds**. After each tick it publishes the five journals to the shared
MongoDB Atlas cluster (database `melbourne_cup_2026`, collection
`trumps_journals` — the existing Atlas user is scoped to that database).
The Vercel function `api/journal.py` serves them; the dashboard falls back
to the deployed JSON copies. Live data no longer touches GitHub.

Installed on `m1pro.local`:

- Code: `/Users/stuartduncan/Services/trumps-top-tips-prototype`.
- LaunchAgent: `~/Library/LaunchAgents/com.trumpstoptips.prototype.plist`.
- State: `~/Library/Application Support/TrumpsTopTipsPrototype`.
- `job.json` records each attempt, collection/analysis successes and errors.
  The five isolated research journals live in the state's `public/` directory.
- `job.log` rotates at 1 MiB, retaining three backups. Separate launchd stdout
  and stderr logs capture startup errors.

The first run seeds journals from the packaged snapshot, preserving existing
measurements and collection times. Later runs never reseed them. A kernel
file lock prevents overlapping ticks, including manual invocations. No missed
interval is replayed while an earlier run is still executing.

To install a fresh copy on another Mac, run from its project directory:

```bash
/opt/homebrew/bin/python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python ops/install_launchd.py \
  --state-dir "$HOME/Library/Application Support/TrumpsTopTipsPrototype"
```

The installer refuses to overwrite an existing agent. It uses the installing
interpreter's absolute path, not macOS's older system Python. This is a user
LaunchAgent: it starts when Stuart logs in after reboot, not before login.
It cannot collect while the machine is asleep or disconnected.

Inspect or stop it on the M1Pro:

```bash
launchctl print "gui/$(id -u)/com.trumpstoptips.prototype"
launchctl bootout "gui/$(id -u)" \
  "$HOME/Library/LaunchAgents/com.trumpstoptips.prototype.plist"
```

To restart a stopped agent, use `launchctl bootstrap` with the same domain and
plist path. Stopping does not delete its journals or uninstall the plist.
Local scheduling removes GitHub runner delays, not upstream RSS lag.

Atlas credentials live in `mongo.env` (chmod 600) in the job's state
directory: `MONGO_URI` plus `MONGO_DB=melbourne_cup_2026`. The job's Python
is the project `.venv` (pymongo installed). On Vercel, set `MONGO_URI` for
Production. `MONGO_DB` is optional and defaults to `melbourne_cup_2026`.

## Logged-out Truth Social browser prototype

An additional, separate LaunchAgent, `com.trumpstoptips.truth-browser`, is
installed on the M1Pro. It uses Chrome with Playwright in `.browser-venv`;
the pinned dependency is in `ops/browser-requirements.txt`. It never attaches
to an existing browser, imports cookies, loads an account profile, or logs in.
Every attempt creates a temporary browser with a fresh context. Any
unexpected Truth Social Authorization header is aborted, without logging
its value.

The reader opens only Trump's public profile and listens for the timeline
response the website itself requests. It does not call the API separately,
scroll for backfill, spoof its user agent, use stealth/proxies, or solve
CAPTCHAs. Reposts retain their original author and Trump's repost timestamp.

**Actual M1Pro result:** the public page's account lookup returned HTTP 403
and the page showed "Not found", with zero initial cookies and zero
Authorization requests. No direct posts were collected. The agent is
therefore installed **paused**, not a working replacement for RSS.

State: `~/Library/Application Support/TrumpsTopTipsTruthBrowser`. `job.json`
records the block and browser audit. Successful future reads would write a
separate `posts.json` with stable direct IDs and first-receipt timestamps.
These files are not merged with RSS or published.

When enabled, launchd requests a tick every five minutes. Login walls,
challenges, HTTP 401/403/429 on the profile or required account endpoints,
and unreadable timelines latch an indefinite pause. Paused ticks perform
no browser or network work. Transient browser/network errors back off,
starting at 15 minutes and capped at six hours. Logs rotate at 1 MiB with
three backups; a file lock prevents overlapping attempts.

Inspect or unload:

```bash
launchctl print "gui/$(id -u)/com.trumpstoptips.truth-browser"
launchctl bootout "gui/$(id -u)" \
  "$HOME/Library/LaunchAgents/com.trumpstoptips.truth-browser.plist"
```

Unpausing requires an explicit manual change to `job.json` after review.
Do not clear the pause automatically to get around an access block. Truth
Social's terms restrict automated extraction; no account does not mean
permission, or protection against IP/browser blocking.

`ops/browser_smoke.py` tests the real reader in Chrome against fully
intercepted offline fixtures (success, HTTP block and aborted Authorization).
Those passing checks validate the mechanism, not live Truth Social access.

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
- The collector is a research experiment, not a trading bot: no brokerage
  keys, no real orders, no position sizing.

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
  backfill. Collection now polls every minute; upstream RSS lag remains unknown.
- **Opportunity rate:** posts per day, tracked-company mentions, mentions in US
  regular hours, and signals, over the last 7 days.
- **Curated archive** is shown separately: it was hand-picked with hindsight.
