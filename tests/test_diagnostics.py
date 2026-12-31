import json
import unittest
from pathlib import Path

from fieldwork import diagnostics, trials


AS_OF = "2026-06-01T00:00:00Z"


def sample(*groups):
    """Make trial groups with at most one attempt per account."""
    rows = [",".join(trials.HEADER)]
    for version, channel, accounts, uses, failures in groups:
        for i in range(accounts):
            key = f"{version}.{channel}.{i}"
            rows.append(f"T{key},{key},2026-05-01T00:00:00Z,trial,{version},{channel}")
            if i < uses:
                event = "failed_use" if i < failures else "use"
                rows.append(f"U{key},{key},2026-05-02T00:00:00Z,{event},,")
    return trials.analyze("\n".join(rows), as_of=AS_OF)


class QualityDiagnostics(unittest.TestCase):
    def test_sample_excess_and_witnesses(self):
        path = Path(__file__).resolve().parents[1] / "examples" / "trials.csv"
        report = trials.analyze(path.read_text(encoding="utf-8"), as_of=AS_OF)
        self.assertEqual(
            [row["failures_per_100"] for row in report["versions"]], [2, 7]
        )
        before = json.dumps(report)
        result = diagnostics.investigate(report)
        self.assertTrue(result["triggered"])
        self.assertFalse(result["causal"])
        self.assertEqual(json.dumps(report), before)
        self.assertEqual(json.loads(json.dumps(result, allow_nan=False)), result)
        failures, refunds = result["signals"]
        self.assertEqual(
            failures,
            {
                "metric": "failures",
                "matched": 4,
                "excluded": 0,
                "peak": {
                    "channel": "direct",
                    "prior_free": False,
                    "base": [1, 40],
                    "current": [7, 80],
                    "delta_pp": 6.25,
                    "excess": 5,
                    "sparse": False,
                    "base_id": "E0315",
                    "current_id": "E0547",
                },
            },
        )
        self.assertEqual(refunds["metric"], "refunds")
        peak = refunds["peak"]
        self.assertEqual((peak["channel"], peak["prior_free"]), ("partner", False))
        self.assertEqual((peak["base"], peak["current"]), ([0, 1], [1, 6]))
        self.assertTrue(peak["sparse"])
        self.assertEqual((peak["base_id"], peak["current_id"]), (None, "E0681"))
        self.assertAlmostEqual(peak["delta_pp"], 100 / 6)
        self.assertEqual(peak["excess"], 1)

    def test_no_trigger_for_missing_flat_or_improving_aggregate(self):
        first = ("v1", "x", 10, 10, 2)
        for more in [
            (),
            (("v2", "x", 10, 0, 0),),
            (("v2", "x", 10, 10, 2),),
            (("v2", "x", 10, 10, 1),),
        ]:
            with self.subTest(more=more):
                result = diagnostics.investigate(sample(first, *more))
                self.assertEqual(
                    result, {"triggered": False, "causal": False, "signals": []}
                )

    def test_excludes_unmatched_and_zero_volume(self):
        data = sample(
            ("v1", "a", 10, 0, 0),
            ("v2", "a", 10, 10, 2),
            ("v1", "b", 10, 10, 0),
            ("v2", "c", 10, 10, 1),
        )
        (signal,) = diagnostics.investigate(data)["signals"]
        self.assertEqual((signal["matched"], signal["excluded"]), (0, 3))
        self.assertIsNone(signal["peak"])

    def test_mix_alone_can_raise_failure_rate(self):
        data = sample(
            ("v1", "a", 30, 30, 0),
            ("v2", "a", 10, 10, 0),
            ("v1", "b", 10, 10, 1),
            ("v2", "b", 30, 30, 3),
        )
        (signal,) = diagnostics.investigate(data)["signals"]
        self.assertEqual(signal["matched"], 2)
        self.assertIsNone(signal["peak"])

    def test_rank_by_rate_then_stable_cell_order(self):
        data = sample(
            ("v1", "a", 10, 5, 0),
            ("v2", "a", 10, 5, 1),
            ("v1", "b", 10, 10, 0),
            ("v2", "b", 10, 10, 2),
            ("v1", "c", 30, 30, 0),
            ("v2", "c", 30, 30, 5),
        )
        data["strata"].reverse()
        (signal,) = diagnostics.investigate(data)["signals"]
        peak = signal["peak"]
        self.assertEqual(peak["channel"], "a")
        self.assertEqual(peak["delta_pp"], 20)
        self.assertTrue(peak["sparse"])
        self.assertEqual(peak["excess"], 1)


if __name__ == "__main__":
    unittest.main()
