"""Recompute conversion changes from counts, independently of a Funnel Audit export."""

import csv
import hashlib
import io
import math
from collections import defaultdict
from dataclasses import dataclass, field
from fractions import Fraction


_HEADERS = {"row_id", "period", "segment", "visitors", "conversions"}
_MAX_COUNT = 2**63 - 1  # Shared with the upstream SQLite representation.
_TERMS = ("within_pp", "mix_pp", "entry_exit_pp")


@dataclass
class _Counts:
    ids: list[str] = field(default_factory=list)
    visitors: int = 0
    conversions: int = 0

    @property
    def rate(self):
        return Fraction(self.conversions, self.visitors) if self.visitors else None


def _count(value: str, record: int) -> int:
    if not (value.isascii() and value.isdecimal()):
        raise ValueError(f"CSV record {record}: counts must be non-negative integers")
    digits = value.lstrip("0") or "0"
    if len(digits) > 19 or int(digits) > _MAX_COUNT:
        raise ValueError(f"CSV record {record}: count exceeds the signed 64-bit range")
    return int(digits)


def _aggregate(text, baseline, compare):
    groups = {baseline: defaultdict(_Counts), compare: defaultdict(_Counts)}
    seen = set()
    reader = csv.DictReader(
        io.StringIO(text.removeprefix("\ufeff"), newline=""), strict=True
    )
    try:
        headers = reader.fieldnames or []
        if len(headers) != len(_HEADERS) or set(headers) != _HEADERS:
            raise ValueError(
                "Expected CSV headers: row_id, period, segment, visitors, conversions"
            )
        for number, row in enumerate(reader, 1):
            if None in row or any(
                not v or not v.strip() or "\x00" in v for v in row.values()
            ):
                raise ValueError(
                    f"CSV record {number}: missing, invalid or extra field"
                )
            row = {key: value.strip() for key, value in row.items()}
            if row["row_id"] in seen:
                raise ValueError(f"CSV record {number}: duplicate row_id")
            seen.add(row["row_id"])
            visitors = _count(row["visitors"], number)
            conversions = _count(row["conversions"], number)
            if conversions > visitors:
                raise ValueError(f"CSV record {number}: conversions exceed visitors")
            if row["period"] in groups:
                total = groups[row["period"]][row["segment"]]
                total.ids.append(row["row_id"])
                total.visitors += visitors
                total.conversions += conversions
    except csv.Error as exc:
        raise ValueError(f"Invalid CSV near line {reader.line_num}: {exc}") from exc
    return len(seen), groups[baseline], groups[compare]


def _period(label, groups):
    if not groups:
        raise ValueError(f"Period {label!r} has no input records")
    visitors = sum(g.visitors for g in groups.values())
    conversions = sum(g.conversions for g in groups.values())
    if not visitors:
        raise ValueError(
            f"Period {label!r} has zero total visitors, so its rate is undefined"
        )
    if visitors > _MAX_COUNT:
        raise ValueError(f"Period {label!r} exceeds the SQLite visitor count range")
    return {
        "label": label,
        "rows": sum(len(g.ids) for g in groups.values()),
        "visitors": visitors,
        "conversions": conversions,
        "rate": Fraction(conversions, visitors),
    }


def _segment(name, left, right, left_size, right_size):
    w0, w1 = Fraction(left.visitors, left_size), Fraction(right.visitors, right_size)
    r0, r1 = left.rate, right.rate
    within = mix = entry = Fraction(0)
    if w0 and w1:
        status = "continuing"
        # Symmetric decomposition. Applying the factor 100 gives percentage points.
        within = 100 * ((w0 + w1) / 2) * (r1 - r0)
        mix = 100 * ((r0 + r1) / 2) * (w1 - w0)
    elif w0:
        status, entry = "exited", -100 * w0 * r0
    elif w1:
        status, entry = "entered", 100 * w1 * r1
    else:
        status = "inactive"
    return {
        "segment": name,
        "status": status,
        "base_ids": left.ids,
        "comp_ids": right.ids,
        "base_rows": len(left.ids),
        "comp_rows": len(right.ids),
        "base_visitors": left.visitors,
        "comp_visitors": right.visitors,
        "base_conversions": left.conversions,
        "comp_conversions": right.conversions,
        "base_rate": r0,
        "comp_rate": r1,
        "base_weight": w0,
        "comp_weight": w1,
        "within_pp": within,
        "mix_pp": mix,
        "entry_exit_pp": entry,
        "change_pp": within + mix + entry,
    }


def _export(values):
    return {k: float(v) if isinstance(v, Fraction) else v for k, v in values.items()}


def analyze(text: str, *, baseline: str = "before", compare: str = "after") -> dict:
    """Compute a JSON-safe report. Preserve CSV line endings and any UTF-8 BOM in text."""
    if not isinstance(text, str):
        raise ValueError("Expected UTF-8 CSV text")
    if (
        any(not isinstance(v, str) or not v.strip() for v in (baseline, compare))
        or baseline == compare
    ):
        raise ValueError("Choose two distinct, non-empty period labels")
    n, left, right = _aggregate(text, baseline, compare)
    base, comp = _period(baseline, left), _period(compare, right)
    segments = [
        _segment(name, left[name], right[name], base["visitors"], comp["visitors"])
        for name in sorted(left.keys() | right.keys())
    ]
    change = 100 * (comp["rate"] - base["rate"])
    effects = {key: sum(s[key] for s in segments) for key in _TERMS}
    if sum(effects.values()) != change:
        raise ArithmeticError(
            "Exact segment contributions do not match the total change"
        )

    active = [s for s in segments if s["status"] != "inactive"]
    reversal = len(active) >= 2 and all(
        s["status"] == "continuing" and change * (s["comp_rate"] - s["base_rate"]) < 0
        for s in active
    )
    # A baseline group that disappeared has no observed comparison rate.
    scenario = None
    if not any(s["status"] == "exited" for s in active):
        scenario = float(sum(s["base_weight"] * s["comp_rate"] for s in active))
    return {
        "schema_version": "fieldwork.funnel/1",
        "source": {
            "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
            "input_rows": n,
        },
        "periods": {"baseline": _export(base), "comparison": _export(comp)},
        "effects": _export({**effects, "change_pp": change}),
        "checks": {"exact_reconciliation": True, "strict_simpson_reversal": reversal},
        "units": {"rate_and_weight": "fraction", "effects": "percentage points"},
        "segments": [_export(s) for s in segments],
        "counterfactual_rate": scenario,
    }


def what_if(report: dict, segment: str, share: float) -> float:
    """Hold both comparison rates fixed. Set one segment's weight to share in [0, 1]."""
    if type(share) not in (int, float, Fraction) or not 0 <= share <= 1:
        raise ValueError("Share must be a fraction between 0 and 1")
    segments = report["segments"]
    if len(segments) != 2 or segment not in [s["segment"] for s in segments]:
        raise ValueError("Select a known segment in a two-segment report")
    share = Fraction(str(share))
    result = Fraction(0)
    for row in segments:
        weight = share if row["segment"] == segment else 1 - share
        if weight:
            if not row["comp_visitors"]:
                raise ValueError(
                    "Cannot assign traffic to a group with an undefined comparison rate"
                )
            result += weight * Fraction(row["comp_conversions"], row["comp_visitors"])
    return float(result)


def _match(actual, expected, path):
    """Compare JSON types as well as values. Python normally treats True as 1."""
    if isinstance(expected, dict):
        if not isinstance(actual, dict) or actual.keys() != expected.keys():
            raise ValueError(f"{path}: unexpected or missing fields")
        for key, value in expected.items():
            _match(actual[key], value, f"{path}.{key}")
    elif isinstance(expected, list):
        if not isinstance(actual, list) or len(actual) != len(expected):
            raise ValueError(f"{path}: unexpected list length or type")
        for i, value in enumerate(expected):
            _match(actual[i], value, f"{path}[{i}]")
    elif isinstance(expected, float):
        # SQLite may round each operand to binary64 before dividing large integers.
        if type(actual) is int and actual == expected:
            return
        if type(actual) is not float or not math.isclose(
            actual, expected, rel_tol=0, abs_tol=3 * math.ulp(expected)
        ):
            raise ValueError(f"{path}: number differs from recomputed value")
    elif type(actual) is not type(expected) or actual != expected:
        raise ValueError(f"{path}: value differs from expected evidence")


def verify(evidence: dict, report: dict) -> bool:
    """Match a Funnel Audit v1 export to a fresh analyze() result, including its input hash."""
    expected = {
        "schema_version": "funnel-audit/1",
        "source": report["source"],
        "periods": report["periods"],
        "effects": report["effects"],
        "checks": {**report["checks"], "sql_replay_agrees": True},
        "units": report["units"],
        "segments": [
            {k: v for k, v in row.items() if k not in {"base_ids", "comp_ids"}}
            for row in report["segments"]
        ],
    }
    _match(evidence, expected, "funnel")
    return True
