"""Reconstruct first-trial cohorts and compare two observed releases.

Rates are ratios except for explicitly named per-100 and percentage-point fields.
All time windows are half-open UTC intervals. See docs/trials.md for assumptions.
"""

import csv
import io
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from fractions import Fraction

HEADER = ("event_id", "account_id", "at", "event", "version", "channel")
EVENTS = {"trial", "free_use", "use", "failed_use", "purchase", "refund"}
LABEL = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}")
STAMP = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(Z|[+]00:00)")
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
WEEK = 7 * 24 * 60 * 60
MIN_SUPPORT = 10


def _utc(value: str, where: str) -> int:
    if isinstance(value, str) and STAMP.fullmatch(value):
        try:
            dt = datetime.fromisoformat(value[:19] + "+00:00")
            return int((dt - EPOCH).total_seconds())
        except ValueError:
            pass
    raise ValueError(
        f"{where}: expected a valid UTC timestamp like 2026-06-01T00:00:00Z"
    )


def _load(db, text, cutoff):
    if not isinstance(text, str):
        raise ValueError("Expected CSV text")
    reader = csv.reader(
        io.StringIO(text.removeprefix("\ufeff"), newline=""), strict=True
    )
    seen = {}
    duplicates = future = count = 0
    try:
        if tuple(next(reader, [])) != HEADER:
            raise ValueError("Expected header " + ",".join(HEADER))
        for row in reader:
            line = f"CSV line {reader.line_num}"
            count += 1
            if count > 100_000:
                raise ValueError("At most 100,000 event rows are supported")
            if len(row) != len(HEADER):
                raise ValueError(f"{line}: expected six columns")
            key, account, ts, kind, version, channel = row
            if not LABEL.fullmatch(key) or not LABEL.fullmatch(account):
                raise ValueError(f"{line}: invalid event_id or account_id")
            if kind not in EVENTS:
                raise ValueError(f"{line}: unknown event type")
            if kind == "trial":
                if not LABEL.fullmatch(version) or not LABEL.fullmatch(channel):
                    raise ValueError(f"{line}: trial requires a version and channel")
            elif version or channel:
                raise ValueError(f"{line}: only trials carry version and channel")
            event = (account, _utc(ts, line), kind, version, channel)
            if key in seen:
                if seen[key] != event:
                    raise ValueError(f"{line}: conflicting event_id {key}")
                duplicates += 1
                continue
            seen[key] = event
            future += event[1] >= cutoff
    except csv.Error as exc:
        raise ValueError(f"CSV line {reader.line_num}: {exc}") from exc

    db.execute(
        "CREATE TABLE events(id TEXT PRIMARY KEY, account TEXT, ts INTEGER, "
        "kind TEXT, version TEXT, channel TEXT)"
    )
    db.executemany(
        "INSERT INTO events VALUES(?,?,?,?,?,?)",
        ((key, *row) for key, row in seen.items() if row[1] < cutoff),
    )
    db.execute("CREATE INDEX by_account ON events(account, ts, id)")
    return dict(input_rows=count, duplicate_rows=duplicates, future_events=future)


# Freeze acquisition attributes at the first trial. Keep one row per account
# before aggregating any outcome. A failed attempt is itself one use.
_COHORT = """
CREATE TEMP TABLE cohort AS
WITH ordered AS (
    SELECT *, ROW_NUMBER() OVER (PARTITION BY account ORDER BY ts, id) AS rn
    FROM events WHERE kind = 'trial'
),
firsts AS (
    SELECT id AS trial_id, account, ts AS start, ts + :week AS stop,
           version, channel FROM ordered WHERE rn = 1
)
SELECT f.*, COUNT(CASE WHEN e.kind='trial' THEN 1 END) - 1 AS repeats,
       MAX(e.kind='trial' AND e.ts=f.start AND
           (e.version<>f.version OR e.channel<>f.channel)) AS ambiguous,
       MAX(e.kind='trial' AND e.version<>f.version AND e.ts<f.stop) AS switched,
       MIN(CASE WHEN e.kind='free_use' AND e.ts<f.start THEN e.id END) AS prior_free_id,
       MIN(CASE WHEN e.kind='purchase' THEN e.ts END) AS first_payment,
       MIN(CASE WHEN e.kind='refund' THEN e.ts END) AS first_refund,
       MIN(CASE WHEN e.kind='refund' AND e.ts<f.stop THEN e.id END) AS refund_id,
       COUNT(CASE WHEN e.ts>=f.start AND e.ts<f.stop AND e.kind IN ('use','failed_use')
             THEN 1 END) AS uses,
       COUNT(CASE WHEN e.ts>=f.start AND e.ts<f.stop AND e.kind='failed_use'
             THEN 1 END) AS failures,
       MIN(CASE WHEN e.ts>=f.start AND e.ts<f.stop AND e.kind='failed_use'
           THEN e.id END) AS failed_use_id
FROM firsts f JOIN events e USING(account)
GROUP BY f.account
"""

_ELIGIBLE = """
CREATE TEMP TABLE eligible AS
SELECT c.*, prior_free_id IS NOT NULL AS prior_free,
       (SELECT MIN(p.id) FROM events p WHERE p.account=c.account
         AND p.kind='purchase' AND p.ts=c.first_payment AND p.ts<c.stop) AS first_purchase_id
FROM cohort c WHERE c.stop <= :cutoff
"""


def _summarize(db, split):
    keys = "version, channel, prior_free" if split else "version"
    query = f"""
        SELECT {keys}, COUNT(*) AS accounts, COUNT(first_purchase_id) AS payers,
               SUM(prior_free) AS prior_free_accounts, SUM(uses) AS uses,
               SUM(failures) AS failures, COUNT(refund_id) AS refunded_payers
        FROM eligible GROUP BY {keys} ORDER BY {keys}
    """
    rows = [dict(row) for row in db.execute(query)]
    for row in rows:
        if split:
            row["prior_free"] = bool(row["prior_free"])
        row["rate"] = row["payers"] / row["accounts"]
        row["failures_per_100"] = (
            100 * row["failures"] / row["uses"] if row["uses"] else None
        )
        row["refund_rate"] = (
            row["refunded_payers"] / row["payers"] if row["payers"] else None
        )
    return rows


def _evidence(db):
    # One witness per cell. Prefer a row that exposes the guardrail events.
    rows = db.execute("""
        SELECT version, channel, prior_free, trial_id, prior_free_id,
               first_purchase_id, failed_use_id, refund_id
        FROM (
            SELECT *, ROW_NUMBER() OVER (
                PARTITION BY version, channel, prior_free
                ORDER BY refund_id IS NULL, failed_use_id IS NULL,
                         first_purchase_id IS NULL, trial_id
            ) AS choice FROM eligible
        ) WHERE choice=1 ORDER BY version, channel, prior_free
    """)
    return [dict(row, prior_free=bool(row["prior_free"])) for row in rows]


def _compare(versions, strata, checks):
    cells = {v["version"]: {} for v in versions}
    for row in strata:
        cells[row["version"]][row["channel"], row["prior_free"]] = row
    shared = set.intersection(*(set(group) for group in cells.values()))
    union = set.union(*(set(group) for group in cells.values()))
    minimum = min(r["accounts"] for r in strata)
    checks.update(
        shared_strata=len(shared) if len(cells) > 1 else 0,
        total_strata=len(union),
        min_cell_size=minimum,
    )
    if len(versions) != 2:
        return None
    base, candidate = versions
    first, second = cells.values()
    flags = []

    def change(numerator, denominator):
        if not base[denominator] or not candidate[denominator]:
            return None
        a = Fraction(base[numerator], base[denominator])
        b = Fraction(candidate[numerator], candidate[denominator])
        return float(100 * (b - a))

    delta = change("payers", "accounts")
    reliability = change("failures", "uses")
    refunds = change("refunded_payers", "payers")
    if reliability is None:
        flags.append("missing_usage")
    elif reliability > 0:
        flags.append("failure_rate_increase")
    if refunds is None:
        flags.append("missing_payers")
    elif refunds > 0:
        flags.append("refund_rate_increase")

    if shared != union:
        flags.append("unmatched_strata")
    if minimum < MIN_SUPPORT:
        flags.append("sparse_strata")
    comparable = shared == union and minimum >= MIN_SUPPORT
    within = mix = None
    if comparable:
        within = mix = Fraction(0)
        opposite = True
        for key in shared:
            a, b = first[key], second[key]
            ra, rb = (Fraction(r["payers"], r["accounts"]) for r in (a, b))
            wa = Fraction(a["accounts"], base["accounts"])
            wb = Fraction(b["accounts"], candidate["accounts"])
            within += 50 * (wa + wb) * (rb - ra)
            mix += 50 * (ra + rb) * (wb - wa)
            opposite &= (rb - ra) * delta < 0
        if opposite:
            flags.append("mix_reversal")
        within, mix = float(within), float(mix)
    return dict(
        baseline=base["version"],
        candidate=candidate["version"],
        delta_pp=delta,
        standardized_delta_pp=within,
        mix_pp=mix,
        reliability_delta_pp=reliability,
        refund_delta_pp=refunds,
        flags=flags,
        comparable=comparable,
        causal=False,
    )


def analyze(text: str, *, as_of: str) -> dict:
    """Analyze a complete CSV event history as of an exclusive UTC cutoff."""
    cutoff = _utc(as_of, "as_of")
    with closing(sqlite3.connect(":memory:")) as db:
        db.row_factory = sqlite3.Row
        checks = _load(db, text, cutoff)
        db.execute(_COHORT, {"week": WEEK})
        for condition, reason in (
            ("ambiguous", "conflicting assignments at first trial"),
            ("first_payment < start", "purchase before first trial"),
            (
                "first_refund IS NOT NULL AND (first_payment IS NULL OR first_refund < first_payment)",
                "refund without a preceding purchase",
            ),
        ):
            bad = db.execute(
                f"SELECT trial_id FROM cohort WHERE {condition} LIMIT 1"
            ).fetchone()
            if bad:
                raise ValueError(f"Trial {bad[0]}: {reason}")
        db.execute(_ELIGIBLE, {"cutoff": cutoff})
        total, repeats = db.execute(
            "SELECT COUNT(*), SUM(repeats) FROM cohort"
        ).fetchone()
        count, switches = db.execute(
            "SELECT COUNT(*), SUM(switched) FROM eligible"
        ).fetchone()
        if not count:
            raise ValueError(
                "No eligible trials with seven complete days of observation"
            )
        checks.update(
            accounts_with_trials=total,
            immature_accounts=total - count,
            repeated_trials=repeats,
            eligible_accounts=count,
            version_switches=switches,
        )
        versions = _summarize(db, False)
        strata = _summarize(db, True)
        if len(strata) > 128:
            raise ValueError("More than 128 observed version/channel/prior-use groups")
        comparison = _compare(versions, strata, checks)
        return dict(
            as_of=as_of,
            versions=versions,
            strata=strata,
            comparison=comparison,
            checks=checks,
            evidence=_evidence(db),
        )
