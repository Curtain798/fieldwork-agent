# Trial conversion fell from 37% to 32%. Should we roll back v2?

**Recommendation — pause expansion and investigate failed requests today.** Conversion improved in all four customer groups. The overall decline reflects a shift toward groups with lower conversion. Failures also increased in every group, so a change in customer mix alone cannot explain away the reliability concern. The evidence does not establish that v2 caused either change.

*Synthetic release review · 200 eligible accounts · Seven days from each first trial · Cutoff 1 June 2026, 00:00 UTC*

## What changed

| Measure | v1 | v2 |
| --- | ---: | ---: |
| Trial accounts that paid | 37/100 (37%) | 32/100 (32%) |
| Accounts that used the free plan before trial | 70/100 (70%) | 30/100 (30%) |
| Failed attempts | 4/200 (2%) | 14/200 (7%) |
| Payers refunded during the trial window | 1/37 (2.70%) | 3/32 (9.38%) |

Direct sign-ups totaled 60 in both cohorts. Within that channel, the number with prior free use halved while the number without it doubled.

| Acquisition channel | Prior free use | v1 paid / eligible | v2 paid / eligible | v1 failed / attempts | v2 failed / attempts |
| --- | --- | ---: | ---: | ---: | ---: |
| Direct | Yes | 20/40 (50%) | 11/20 (55%) | 1/80 | 2/40 |
| Direct | No | 4/20 (20%) | 10/40 (25%) | 1/40 | 7/80 |
| Partner | Yes | 12/30 (40%) | 5/10 (50%) | 1/60 | 1/20 |
| Partner | No | 1/10 (10%) | 6/30 (20%) | 1/20 | 4/60 |

Using the [average weights and rates of the two cohorts](trials.md#comparison-and-evidence), conversion gains within groups contributed **+7 percentage points**. The change in group shares contributed **−12 points**. Together they reconcile the **5-point decline**.

## Where to look first

**Reliability.** Direct sign-ups without previous free use saw the largest increase, from 2.5 to 8.75 failures per 100 attempts. At the v1 rate, 80 attempts would imply two failures. We observed seven, **five above that benchmark**. Start with [E0315](../examples/trials.csv#L316) and [E0547](../examples/trials.csv#L548). Both accounts later paid, so a failed request alone does not explain a lost sale.

**Refunds.** Among partner sign-ups without prior free use, refunds went from 0/1 to 1/6 payers. A single event, [E0681](../examples/trials.csv#L682), accounts for the entire increase in that group. Review that case before treating the rate as a trend. The [follow-up rules](diagnostics.md) flag both denominators as sparse.

**Assignment.** The [event log](../examples/trials.csv) contains one repeated delivery, one event at the cutoff and one trial with incomplete follow-up. The analysis excludes those from the counts. One eligible account [started on v1](../examples/trials.csv#L3) and [also tried v2](../examples/trials.csv#L775). Its outcomes stay with v1. The log does not identify which version served each request.

## What would change the decision?

Check error codes and the actual serving version first. If the team can safely continue a limited comparison, randomize accounts within the four groups and keep assignments stable. Track failed attempts per 100 uses for seven days, accounting for repeated attempts by the same account. Keep payment and refund rates alongside that measure.

For example, agree **before** testing that two extra failures per 100 uses would be unacceptable. If the upper bound of a 95% confidence interval for the increase falls below two, the test rules out that size of regression. If the lower bound exceeds two, halt the rollout and investigate a fix. If the interval spans two, the result remains inconclusive.

## Reproduce locally

Run from the repository root with Python 3.10 or newer.

```sh
python -m fieldwork ask "Trial conversion dropped. Should we roll back?" --case trials --lang en
python -m fieldwork ask "How did failures and refunds change?" --case trials --input examples/trials.csv --as-of 2026-06-01T00:00:00Z --lang en
```

The second command reads the same synthetic file explicitly. See the [event definitions](trials.md#input-contract) and [diagnostic tests](../tests/test_diagnostics.py) to check the calculations.
