# Release investigation

Should the team roll back v2 after a drop in trial conversion? Use the [synthetic event log](../examples/trials.csv) to separate changes in who started trials from changes in how people converted.

## Reproduce the findings

From the project root, run the following Python code. The engine uses the standard library, including SQLite.

```python
from pathlib import Path
from fieldwork.trials import analyze

text = Path("examples/trials.csv").read_text(encoding="utf-8")
result = analyze(text, as_of="2026-06-01T00:00:00Z")
print(result["checks"], result["comparison"])
```

The [generator](../scripts/make_trials.py) contains the eight fixed cells and writes the synthetic CSV when run with `python scripts/make_trials.py`. Run the [tests](../tests/test_trials.py) with `python -m unittest discover -s tests -p test_trials.py`.

| Measure | v1 | v2 |
| --- | ---: | ---: |
| Eligible accounts | 100 | 100 |
| Accounts with prior free use | 70 | 30 |
| Paid within seven days | 37 | 32 |
| Failed attempts / all attempts | 4 / 200 | 14 / 200 |
| Payers refunded within the trial window | 1 / 37 | 3 / 32 |

| Acquisition channel | Prior free use | v1 paid / eligible | v2 paid / eligible |
| --- | --- | ---: | ---: |
| Direct | Yes | 20 / 40 | 11 / 20 |
| Partner | Yes | 12 / 30 | 5 / 10 |
| Direct | No | 4 / 20 | 10 / 40 |
| Partner | No | 1 / 10 | 6 / 30 |

Every cell improved, yet overall conversion fell **5 percentage points**. The changing profile of trial users contributed −12 points and the within-cell improvements contributed +7 points. At the same time, failed attempts climbed from 2 to 7 per 100 attempts. Review failure logs by channel and release, check assignment integrity and compare cohorts under controlled allocation before attributing the decline to v2. Only four payers received refunds across both groups, so check individual cases.

## Input contract

Use a complete, pseudonymous event history with a stable account identifier. The engine assumes complete capture through the supplied cutoff. Missing history can hide earlier trials or make existing users look new. Use a separate event ID for every attempt and one outcome event per attempt.

```csv
event_id,account_id,at,event,version,channel
E0001,A001,2026-04-27T08:00:00Z,free_use,,
E0002,A001,2026-05-01T08:00:00Z,trial,v1,direct
E0003,A001,2026-05-01T08:05:00Z,failed_use,,
E0004,A001,2026-05-02T08:00:00Z,use,,
E0005,A001,2026-05-03T08:00:00Z,purchase,,
E0006,A001,2026-05-04T08:00:00Z,refund,,
```

- Keep these six columns in this order. IDs, versions and channels use 1–64 ASCII characters, beginning with a letter or digit. Subsequent characters may also include periods, underscores or hyphens. Only `trial` rows carry both a version and a channel. The supported event labels are exactly those in the example above.
- Supply UTC timestamps to whole-second precision ending in `Z` or `+00:00`. The required `as_of` cutoff is exclusive. The loader validates every row and deduplicates by event ID before removing events at or after the cutoff. A repeated ID with a different payload raises an error.
- The first trial per account fixes the version and channel. Ambiguous assignments at the same first timestamp raise an error. Later trials never reset the window. `repeated_trials` counts extra trials before the cutoff, while `version_switches` counts eligible accounts that started a trial on another version inside their original window. The example has one such account, A001. All its outcomes stay assigned to v1, even after its v2 trial. The event log does not identify the version that served each individual request.
- Only accounts with a full seven days of observation enter the denominator. Accounts without trials are ignored. Prior free usage means at least one `free_use` **strictly before** the first trial. Paid accounts must have a first purchase inside the interval from the trial start inclusive to 168 hours later exclusive. A purchase preceding the trial raises an error.
- Successful `use` and unsuccessful `failed_use` each count as one attempt during that interval. A payer with any refund in the same window counts once as refunded, even with multiple purchases or refunds. Refunds must occur at or after the first payment. This measures early account-level refunds. It does not match invoices or track later refunds.
- The standalone engine accepts up to 100,000 rows and 128 observed version/channel/prior-use groups. If there is no eligible trial it raises an error. When there are no attempts or no payers, the corresponding rate and its change are null.

## Comparison and evidence

`versions` and `strata` return counts and rates. `rate` and `refund_rate` are proportions, `failures_per_100` is already scaled, and fields ending in `_pp` are percentage points. `evidence` gives one example per observed cell, prioritizing records with refunds, failed uses or purchases. Search the CSV by each returned event ID to follow that account's history. These examples illustrate membership. All eligible accounts contribute to the aggregates.

The sample has 777 event rows. One is a duplicate and one is outside the snapshot. Of 201 accounts with trials, one is still immature. In addition to the first trial on each account there is one repeated trial. Check these counts in `checks` before interpreting the totals.

The engine returns a comparison only for exactly two eligible versions. The first version in case-sensitive lexicographic order is the baseline. Name versions accordingly, for example `01-old` and `02-new`. If any channel/prior-use group appears in just one version (`unmatched_strata`) or any observed cell has fewer than 10 accounts (`sparse_strata`), `comparable` is false. Only unadjusted changes are reported. Ten is an explicit display threshold, with no claim of statistical power.

For supported comparisons, let each cell's weight be its share of all eligible accounts in its arm. Let its rate be the paid fraction. The [engine](../fieldwork/trials.py) uses exact fractions before returning numbers.

- `standardized_delta_pp` sums each cell's change in rate multiplied by its mean weight across the two versions, scaled by 100.
- `mix_pp` sums each cell's change in weight multiplied by its mean rate across the two versions, scaled by 100.
- These terms sum to `delta_pp`. A `mix_reversal` requires every cell to move strictly against the overall change.

`failure_rate_increase` and `refund_rate_increase` flag any observed increase in the raw rates, without a significance test. `missing_usage` and `missing_payers` flag unavailable comparisons. Even with common support, hidden confounding, switching, incomplete logging or changes in exposure may affect the result. The `causal` field always remains false.
