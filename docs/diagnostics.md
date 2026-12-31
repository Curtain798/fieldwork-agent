# Where should the team check first?

The [trial investigation](trials.md) measures overall quality. A follow-up step in [diagnostics.py](../fieldwork/diagnostics.py) runs only for rates that increased. It checks failed uses per hundred attempts and refunded payers per hundred payers independently. An unavailable or unchanged rate cannot trigger that branch.

## A worked example

In the [synthetic event log](../examples/trials.csv), failed attempts rose from **4/200 to 14/200**, or 2 to 7 per hundred uses. Which observed group had the largest increase?

| Channel and prior free use | v1 failures / attempts | v2 failures / attempts | Change per 100 |
| --- | ---: | ---: | ---: |
| Direct, no prior use | 1 / 40 | 7 / 80 | +6.25 |
| Direct, prior use | 1 / 80 | 2 / 40 | +3.75 |
| Partner, no prior use | 1 / 20 | 4 / 60 | +1.67 |
| Partner, prior use | 1 / 60 | 1 / 20 | +3.33 |

Begin with direct sign-ups without previous free use. At the previous rate of 1/40, 80 attempts would imply two failures. Seven were observed, giving **five above that benchmark**. Inspect event IDs `E0315` and `E0547` as examples from the two cohorts. These IDs represent individual events. The aggregate calculation uses every qualifying attempt.

Refunds also rose. The largest observed rate increase was in partner sign-ups without prior free use, from 0/1 to 1/6. One refunded payer (`E0681`) produced the entire difference. With so few payers, check the underlying support case and wait for more observations before generalizing.

## Reading the output

`diagnostics.investigate(report)` takes a [trials.analyze](../fieldwork/trials.py) result. `signals` contains one record per elevated metric. `matched` counts channel and prior-use pairs with nonzero denominators in both versions. `excluded` counts all other pairs. A signal can have a null `peak` when every matched group was flat or improved, or when no group had usable data on both sides.

For each matched group, compute the current rate minus the baseline rate using exact fractions. Select the largest strictly positive difference. Ties use channel name, then no prior use before prior use. `base` and `current` give numerator and denominator. `delta_pp` is the rate difference times 100. `excess` equals that difference times the current denominator, before percentage scaling. The benchmark may be fractional. It measures a gap at the current volume and does not partition the total change across groups.

- `sparse` is true when either group has fewer than ten accounts or either denominator is below ten. Treat this as a prompt for inspection only.
- `base_id` and `current_id` point to a matching event from the trial engine's example account. If no such event is available, the ID stays null. A null citation alone cannot establish a zero count.
- `causal` stays false. Selecting the largest observed increase can amplify noise, repeated uses by one account can be correlated, and the release groups may differ in unobserved ways. Review request logs and allocation before making a rollout decision.
