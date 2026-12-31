"""Investigate observed trial quality increases in matched groups only."""

from fractions import Fraction

from .trials import MIN_SUPPORT


def _drill(report, metric, numerator, denominator, witness):
    comparison = report["comparison"]
    arms = (comparison["baseline"], comparison["candidate"])

    def key(row):
        return row["version"], row["channel"], row["prior_free"]

    cells = {key(row): row for row in report["strata"]}
    events = {key(row): row.get(witness) for row in report["evidence"]}
    groups = {(channel, prior) for _, channel, prior in cells}
    matched = 0
    peak = None
    highest = Fraction(0)

    # Sorting makes a rate tie reproducible even when input rows are reordered.
    for channel, prior in sorted(groups):
        keys = [(arm, channel, prior) for arm in arms]
        if any(k not in cells or not cells[k][denominator] for k in keys):
            continue
        matched += 1
        a, b = (cells[k] for k in keys)
        base = [a[numerator], a[denominator]]
        current = [b[numerator], b[denominator]]
        change = Fraction(*current) - Fraction(*base)
        if change <= highest:
            continue
        highest = change
        peak = {
            "channel": channel,
            "prior_free": prior,
            "base": base,
            "current": current,
            "delta_pp": float(100 * change),
            "excess": float(current[1] * change),
            "sparse": min(a["accounts"], b["accounts"], base[1], current[1])
            < MIN_SUPPORT,
            "base_id": events.get(keys[0]),
            "current_id": events.get(keys[1]),
        }
    return {
        "metric": metric,
        "matched": matched,
        "excluded": len(groups) - matched,
        "peak": peak,
    }


def investigate(report: dict) -> dict:
    """Follow up positive aggregate changes in a trials.analyze result."""
    comparison = report.get("comparison") or {}
    signals = []
    if (comparison.get("reliability_delta_pp") or 0) > 0:
        signals.append(_drill(report, "failures", "failures", "uses", "failed_use_id"))
    if (comparison.get("refund_delta_pp") or 0) > 0:
        signals.append(
            _drill(report, "refunds", "refunded_payers", "payers", "refund_id")
        )
    return {"triggered": bool(signals), "causal": False, "signals": signals}
