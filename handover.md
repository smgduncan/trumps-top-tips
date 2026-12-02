# Trump's Top Tips handover, 2 December 2026

Canonical repository: <https://github.com/smgduncan/trumps-top-tips> (main).
Live site: <https://trumps-top-tips.vercel.app>. Research ledger only: no
orders, brokerage keys or trading actions.

## Problems found (1 December)

- **Smart Money was frozen.** The scheduled workflow only ran
  `watch/desk.py`. `history/smart_money.py` was never scheduled, and it read
  only the curated `events.json`, so new posts could never reach it. The live
  section still showed 27 Nov.
- **Collection was irregular.** The cron ran only in US weekday market hours
  plus one 22:00 UTC sweep, and GitHub dropped most of those. Only three
  scheduled runs appeared between 27 Nov and 1 Dec. Weekend and overnight
  posts waited for the next weekday.
- **False Intel signals.** Substring matching treated "Intelligence" as Intel.
  The two newest INTC signals (posts 43771, 43772) were false.
- Only the first 40 feed items were considered, posts dropping out of the RSS
  window lost their pending marks, and a still-trading daily bar could be
  frozen as the "close".

## What changed

- `watch/collect.py`: every dated RSS post is retained in
  `public/posts.json`, with a stable `first_seen_at`. An empty or malformed
  feed raises and the previous archive is kept.
- `watch/desk.py`: whole-word company matching; all retained posts are
  considered; recorded entry prices, observation times and closes are never
  overwritten; pending marks retry after a post leaves the RSS; daily closes
  only count after 16:00 New York; entry after a session-crossing t+5m uses
  the next open. Fetches retry transient HTTP errors.
- Legacy false signals are moved to `rejected_signals` in `watch.json`
  (auditable, excluded from the active table).
- `history/smart_money.py`: new company mentions from `posts.json` become live
  rows, even when sentiment is neutral, one row per company. Uses completed
  bars only; no hourly data is passed off as five-minute data. Successful live
  measurements survive later provider outages and Yahoo's ~55-day five-minute
  retention. Curated rows are preserved as historical snapshots
  (`--refresh-archive` recomputes them explicitly).
- `watch/refresh.py`: one entry point runs collection, watch, Smart Money and
  writes `public/health.json`. Each stage fails independently and keeps its
  previous journal.
- `.github/workflows/watch.yml`: runs at minutes 7, 22, 37, 52 of every hour,
  every day; runs all Python and Node tests; commits the four live journals;
  then fails visibly (`watch.health --check`) on feed/price errors.
- `.github/workflows/health.yml`: independent hourly check that fails if any
  stage has not succeeded for 120 minutes or the newest archived post is older
  than 72 hours. This catches runs GitHub silently skips.
- Dashboard: a feed-health banner (wall-clock based, polls every minute),
  a "recent collected posts" panel, and Smart Money origin/time/data-status
  columns.
- **Deploy volume:** a 15-minute schedule would exceed Vercel Hobby's daily
  deployment limit. `vercel.json` has an `ignoreCommand` that skips builds
  when a commit changes only the four live journals. The dashboard reads those
  journals from `raw.githubusercontent.com` (falls back to the deployed copy),
  so data stays current without a deploy. Raw GitHub caches for ~5 minutes.

## Validation

- 26 Python tests and 4 Node tests pass locally (feed failure, missed runs,
  source lag, post retention beyond 40 items, false Intel migration,
  non-aligned publication times, preserved measurements, HTML escaping).
- Real-feed refresh: 100 posts, 3 active NVDA signals, 2 rejected INTC,
  3 live Smart Money rows, healthy, about 5 seconds.
- See the bottom of this file for the post-push GitHub Actions and live-site
  checks.

## Known limits

- GitHub cron is best effort; the health workflow detects gaps but cannot
  force runs. Failure notifications are GitHub's normal Actions emails.
- Posts come from trumpstruth.org, not Truth Social directly; its lag is
  unknown. Image/video-only posts carry no text, so cannot match companies.
- Pre-market or overnight posts have no regular-session five-minute bars, so
  their pre-event volume fields stay blank and the row is `partial`.
- Repository history grows with a journal commit roughly every 15 minutes.

## Post-push checks (2 December, Sydney morning)

- Pushed `24e29ff` to main. The gh token needed the `workflow` scope, which
  Stuart granted.
- Manually dispatched runs: Observation desk succeeded (15 + 11 Python tests,
  4 Node tests, "Pipeline healthy: 100 posts, 3 signals, 3 live Smart Money
  rows", journal commit `9700b85`). Feed freshness succeeded.
- Vercel: `24e29ff` deployed (READY). The journal-only `9700b85` was skipped
  by `ignoreCommand` (CANCELED), as intended.
- Live site after the ~5-minute raw GitHub cache expired: Smart Money
  "As of 02 Dec 2026, 10:09" with collected-post rows; Signal watch shows the
  3 NVDA signals, with the false INTC rows removed; feed banner "Feed checks are
  current".
- Next check: confirm the scheduled runs at :07/:22/:37/:52 actually appear in
  the Actions list over the next day, and that Feed freshness stays green.

## Thesis scorecard (2 December, later)

Stuart asked for any further metrics that test "can we monetise Trump's
statements". Added `history/scorecard.py` -> `public/scorecard.json`, run as a
fifth stage of `watch/refresh.py` (failure is recorded in `health.json` and
keeps the old file), shown as dashboard section 05 "Thesis scorecard".

Metrics (definitions in the README):

- Signal edge after an assumed **10 bp** round-trip cost, same-day and T+2,
  raw and versus sector, with t-stat and break-even cost. Overlapping signals
  (same asset and entry time) count as one independent event. Verdicts are
  withheld below **20** events.
- Priced-in gap and share of the move left for a t+5m entrant.
- Unusual pre-post volume share (> 2× typical).
- Our collection delay (excludes the backfill; floor is the 15-minute poll).
- Seven-day opportunity rate: posts, company mentions, in-session mentions.
- Curated archive excess return, labelled as hindsight-selected.

First real values (2 Dec 10:20 Sydney): 2 independent NVDA events;
same-day +1.22% mean (break-even 122 bp), T+2 -8.44%; vs sector +0.34% and
-0.51%. All "insufficient sample". Curated archive +3.07% vs sector, t = 1.17,
13 rows. 64 posts in 7 days (9.1/day), none naming a tracked company. One new
post collected 3.2 minutes after publication.

Reading so far: there is no evidence yet of a tradeable edge. Tracked-company
mentions are rare (none in the past week). The 10 bp cost and 20-event
threshold are assumptions to revisit as the sample grows.

`scorecard.json` is a live journal: it is committed by the workflow, excluded
from Vercel builds and read from raw GitHub, like the other four.

Validation: 32 Python tests (15 watch, 17 history) and 5 Node tests pass. A real
refresh was healthy and the section rendered locally with no page errors.

Post-push (scorecard): `0be4a01` deployed (READY); the journal commit
`334f825` was skipped by Vercel as intended. A dispatched run passed (15 + 17
Python, 5 Node tests, healthy) and the live section 05 shows the figures above.
As of 23:25 UTC no *scheduled* run has fired yet under the new cron (only
manual dispatches since the 23:08 UTC push). GitHub can take a while to pick
up a changed schedule; the hourly Feed freshness check will go red if
collection stays silent for two hours.

## M1Pro launchd prototype (2 December, 13:14 Sydney)

Stuart confirmed that the M1Pro runs continuously as the home server and
requested a launchd prototype. Connected using the existing trusted SSH host
`m1pro.local`. Its old `~/trumps-top-tips` checkout and all existing
`com.stustoptips.*` and home-automation jobs were left untouched.

- New code copy: `/Users/stuartduncan/Services/trumps-top-tips-prototype`.
- New user LaunchAgent:
  `~/Library/LaunchAgents/com.trumpstoptips.prototype.plist`, loaded in
  `gui/501`, with `RunAtLoad` and `StartInterval: 60`.
- Interpreter: Homebrew Python 3.14, resolved to an absolute path. The system
  Python is 3.9, too old for the existing project.
- `watch/local_job.py` collects the existing RSS source every minute. The
  first tick and every 15 minutes thereafter run the full research refresh.
  A failed tick exits nonzero and is retried at the next scheduled interval;
  price analysis runs on the 15-minute interval.
- Separate state:
  `~/Library/Application Support/TrumpsTopTipsPrototype`. Its `public/`
  contains the five journals. They are seeded once from the packaged snapshot
  so old measurements and first-seen times survive. Curated events remain
  read-only in the code copy.
- `job.json` records attempts, run count, collection/analysis successes,
  latest post and errors. `job.log` rotates at 1 MiB with three backups.
  `launchd.out.log` and `launchd.err.log` capture startup errors.
- A kernel file lock prevents manual/scheduled overlap and releases on crash.
- `ops/install_launchd.py` creates and bootstraps the agent, refusing to
  overwrite an existing plist. README includes install/status/stop commands.

Validation on the delivered M1Pro code: 37 Python tests (20 watch, 17 history)
and 5 Node tests pass, including the real-entry-point overlap test. Initial
full refresh: **4.71 seconds**, healthy, 101 posts, 3 signals and 3 live Smart
Money rows. Subsequent collection ticks logged **1.32 and 1.16 seconds**.
An event-based observer confirmed two further automatic scheduled ticks,
reaching run count 4 at `2026-12-02T02:14:35Z`, healthy with no errors.

This is a shadow prototype: **no GitHub commits/pushes, no live-site cutover,
no trading, and no GitHub workflow changes**. Local implementation/docs are
not committed or pushed. The existing public dashboard still uses GitHub's
journals. A later cutover needs a publishing strategy that preserves
one-minute collection timestamps without minute-by-minute Git commits.

Limits: still uses trumpstruth.org with unknown source lag. This LaunchAgent
starts at user login after reboot, not before login, and cannot collect
while the server sleeps or has no network. The current GUI domain was
available and bootstrap succeeded.

Validation also exposed an existing pipeline test that did not redirect the
scorecard output into its temporary directory. Fixed that isolation leak
and restored only the fixture-generated journal change. Tests now leave
all five source journals unchanged.

To stop without deleting data (run on M1Pro):

```bash
launchctl bootout "gui/$(id -u)" \
  "$HOME/Library/LaunchAgents/com.trumpstoptips.prototype.plist"
```

Use `launchctl bootstrap` with the same domain and plist to restart. The
plist remains installed unless deliberately removed.

## Direct browser prototype (2 December, 13:24 Sydney)

Stuart requested a browser-based direct Truth Social process, explicitly
without a user account. Added `watch/browser_source.py`, `watch/browser_job.py`,
8 unit tests and `ops/browser_smoke.py`. The installer now accepts
`--collector browser` without changing the default RSS agent.

- Uses the M1Pro's installed Google Chrome 158 and Playwright 1.65.3
  (current release verified against PyPI), in the prototype's `.browser-venv`.
  An initial older automation version timed out; the matched version launched
  successfully. No separate Chrome was installed and no user profile touched.
- Each attempt launches temporary, headless Chrome with a fresh,
  non-persistent context. No login, storage-state import, persistent cookies,
  proxies, stealth, CAPTCHA solving, or user-agent spoofing.
- Captures the website's naturally requested public timeline JSON; does not
  make additional API fetches. Unexpected Truth Social Authorization headers
  are aborted; header values are never saved or logged.
- Preserves exact original publication timestamps, direct IDs, media metadata,
  and the distinct author/time of reposts. Archives only validated batches.
- New LaunchAgent:
  `~/Library/LaunchAgents/com.trumpstoptips.truth-browser.plist`.
  Interpreter: `.browser-venv/bin/python`, interval 300 seconds, RunAtLoad.
- New independent state:
  `~/Library/Application Support/TrumpsTopTipsTruthBrowser`.
  A block latches `paused: true` in `job.json`; subsequent ticks do no browser
  or network work. No automatic clearing of the pause. Transient errors back
  off from 15 minutes up to six hours. Kernel overlap lock and rotating logs.

**Actual live probe:** fresh Chrome had 0 initial cookies and sent 0
Authorization requests. Truth Social returned HTTP 403 on account lookup
and rendered "Not found / This resource could not be found", with no timeline
response or posts. This proves logged-out access was blocked from this
browser/network, not that an account was used. The exact blocking rule is
unknown. The probe took 22.56 seconds including its response deadline.

The agent was installed already **paused**, recording this observed probe
result, so installation did not trigger another live attempt. It is not a
working direct feed. The existing one-minute RSS prototype and all public
GitHub/Vercel behaviour remain unchanged.

Validation: 45 Python tests (28 watch, 17 history) and 5 Node tests pass.
Real Chrome offline smoke scenarios pass: public timeline extraction,
HTTP 403 detection, and aborting an unexpected Authorization request.
All fixture traffic is intercepted; those successes are not evidence that
Truth Social live access works. No tests alter the five source journals.

The terms restriction on automated extraction still applies; lack of a user
account does not eliminate IP/browser blocking or confer permission.
README includes status and unload commands. Code/docs remain uncommitted.

## RSS and Atlas cutover (2 December)

Stuart chose to keep RSS, publish the M1Pro journals to the existing Atlas
cluster, and remove GitHub collection runners. This supersedes the shadow-only
and GitHub-publishing descriptions above.

- RSS collection: every 60 seconds; full research refresh: every 900 seconds.
- M1Pro code remains in `~/Services/trumps-top-tips-prototype`; the existing
  `com.trumpstoptips.prototype` agent now uses that directory's `.venv` Python.
- `watch/atlas.py` publishes five journals after each tick. Local journals
  remain the recovery copy. Publishing failures are recorded in `job.json`
  and `job.log`, independently of collection health.
- Atlas database: `melbourne_cup_2026`; separate collection: `trumps_journals`.
  The existing credential lacks access to a new `trumps_top_tips` database,
  so the code defaults to the verified database without changing Atlas roles.
  `MONGO_DB` can override this default.
- M1Pro credentials: mode-600 `mongo.env` in
  `~/Library/Application Support/TrumpsTopTipsPrototype`. Never commit it.
- Vercel `api/journal.py` is a read-only public endpoint, restricted to the
  five known journal names. It reads the server-side `MONGO_URI`, which Stuart
  has added to Production. The browser never receives database credentials.
- Dashboard now polls `/api/journal?name=...` rather than raw GitHub, with
  deployed JSON snapshots as fallback. Curated data remains static.
- Both scheduled workflows, `watch.yml` and `health.yml`, are removed.
  GitHub holds code and snapshot data only. No recurring data commits.
- Direct browser experiment remains paused after its observed 403.

Pre-push validation: all five Atlas documents were written and read back.
The reinstalled LaunchAgent's first tick published successfully, healthy,
101 posts, no publish error, about 1.91 seconds. Full test suite: 56 Python
(39 watch, 17 history) and 6 Node tests, including API-first loading and
snapshot fallback.

Post-push checks:

- Cutover commit `689a77d` pushed to main; its Vercel deployment serves the
  five `/api/journal` routes with HTTP 200.
- Live dashboard loads all five Atlas endpoints, with no raw GitHub requests,
  shows "Feed checks are current", 101 retained posts, and no JavaScript errors.
- M1Pro run count reached 98; scheduled publishing succeeded at
  `2026-12-02T03:49:41Z`, with no publish error and 2.29 seconds elapsed.
- Production contains `MONGO_URI`; no additional setting is required because
  the database default matches the verified collection.
- Removed the remaining banner text about GitHub scheduling after checking
  the real page.
