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
