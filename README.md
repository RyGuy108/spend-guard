# spend-guard

"Keep moving the money to whatever brings in customers" is easy to say and
hard to do for a small business. The numbers are tiny, so three leads
against one is mostly noise. And on Meta, a big budget edit sends an ad set
back into its learning phase, where it costs more until it collects about 50
results in a week. Move too fast and you pay for it; move on noise and you
starve the ad that was actually working.

spend-guard proposes the day's budget moves. Each one has to pass three
tests:

1. **The evidence is real.** Each ad set's results per dollar are estimated
   with a Gamma-Poisson model whose prior is the account's own rate, with
   recent days weighted more. A move needs an 80% chance (by default) that
   the ad set beats, or trails, the account.
2. **The ad set isn't learning.** An ad set changed in the last 7 days with
   fewer than 50 results since is left alone; so is one changed in the last
   3 days.
3. **The step is small.** No budget moves more than 20% at once (the common
   rule of thumb for an edit that doesn't restart learning).

On top of that:

- **The owner's total stays the total.** Money freed from cuts and pauses
  goes to the ad sets most likely to be good. If nothing can take it, it's
  reported as unspent rather than forced onto a weak ad. A new total only
  comes from the owner (`--total`), and a big change is spread over steps.
- **Pause on no results.** An ad set that has spent 3x the target cost per
  result since its last change with nothing to show is paused.
- **Tired creative.** When results per dollar drop sharply this week against
  the week before, the ad set is flagged for new creative and gets no extra
  money until then.
- **Every move says why**, with the cost per result and its 80% range.

Standard library only. Python 3.9+. Deterministic (seeded draws), so the
same data always gives the same plan.

## Use

```bash
pip install .
python examples/make_examples.py
spend-guard --daily examples/daily.csv --edits examples/edits.csv --today 2026-12-13
```

### Example output

- **Daily budget:** $155.00 now, $155.00 after
- **Moves:** 2 raise, 1 cut, 1 pause, 1 held while learning
- **New creative due:** youtube-shorts

| Ad set | Channel | Now | After | Change | Action | Cost per result (80% range) | Why |
|---|---|---:|---:|---:|---|---|---|
| tiktok-test | TikTok | $10.00 | $0.00 | -100.0% | pause | $59.63 ($25.48-$173.80) | $80 spent since the last change with no results, over 3x the $14 target cost. |
| google-generic | Google | $30.00 | $26.00 | -13.3% | cut | $33.05 ($21.37-$54.34) | 11 results for $420. Under 1% chance it beats the account's $14.36 per result. Cut kept smaller so the daily total is still spent. |
| meta-lookalike | Meta | $40.00 | $48.00 | +20.0% | raise | $9.47 ($7.62-$11.88) | 62 results for $560. 98% chance it beats the account's $14.36 per result. |
| meta-broad | Meta | $30.00 | $36.00 | +20.0% | top up | $15.12 ($11.16-$21.35) | 28 results for $420. Not clearly better or worse yet (42%). Moved to keep the daily total. |
| youtube-shorts | YouTube | $25.00 | $25.00 | +0.0% | hold | $18.03 ($12.55-$26.82) | 25 results for $350. Not clearly better or worse yet (21%). Results per dollar fell this week; time for new creative. |
| google-brand | Google | $20.00 | $20.00 | +0.0% | hold: learning | $10.03 ($7.52-$13.92) | Changed 3 days ago with 6 results since; an edit now would restart learning. |

Inputs:

- `daily.csv`: `date, channel, ad_set, spend, conversions, budget`, one row per
  ad set per day.
- `edits.csv`: `ad_set, date, kind`, each significant edit or launch.

`--format json` gives the same plan for a scheduler or an approval screen.

## Design notes

- The prior is the account, not zero. A new ad set starts at the account's
  average and has to earn its way up or down.
- The tool proposes, it doesn't call ad APIs. Applying the plan, and asking
  the owner before anything that changes their total, stays with the
  product.

## Tests

```bash
python -m unittest discover -s tests -t . -v
```
