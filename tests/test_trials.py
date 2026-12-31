import csv
import io
import unittest
from pathlib import Path

from fieldwork.trials import HEADER, analyze

ROOT = Path(__file__).resolve().parents[1]
AS_OF = "2026-06-01T00:00:00Z"
TRIAL = "T,a,2026-05-25T00:00:00Z,trial,v1,direct"


def run_events(*rows, cutoff=AS_OF):
    text = "\n".join([",".join(HEADER), *rows])
    return analyze(text, as_of=cutoff)


class TrialAnalysis(unittest.TestCase):
    def test_synthetic_baseline_and_evidence(self):
        raw = (ROOT / "examples" / "trials.csv").read_text(encoding="utf-8")
        result = analyze(raw, as_of=AS_OF)
        self.assertEqual(
            result["checks"],
            {
                "input_rows": 777,
                "duplicate_rows": 1,
                "future_events": 1,
                "accounts_with_trials": 201,
                "immature_accounts": 1,
                "repeated_trials": 1,
                "eligible_accounts": 200,
                "version_switches": 1,
                "min_cell_size": 10,
                "shared_strata": 4,
                "total_strata": 4,
            },
        )
        a, b = result["versions"]
        self.assertEqual((a["rate"], b["rate"]), (0.37, 0.32))
        self.assertEqual((a["prior_free_accounts"], b["prior_free_accounts"]), (70, 30))
        self.assertEqual((a["failures_per_100"], b["failures_per_100"]), (2, 7))
        self.assertEqual((a["refund_rate"], b["refund_rate"]), (1 / 37, 3 / 32))
        c = result["comparison"]
        self.assertEqual(c["delta_pp"], -5)
        self.assertEqual(c["standardized_delta_pp"], 7)
        self.assertEqual(c["mix_pp"], -12)
        self.assertEqual(c["reliability_delta_pp"], 5)
        self.assertAlmostEqual(c["refund_delta_pp"], 100 * (3 / 32 - 1 / 37))
        self.assertEqual(
            c["flags"],
            ["failure_rate_increase", "refund_rate_increase", "mix_reversal"],
        )
        self.assertTrue(c["comparable"])
        self.assertFalse(c["causal"])
        source = {r["event_id"]: r for r in csv.DictReader(io.StringIO(raw))}
        self.assertEqual(len(result["evidence"]), 8)
        for item in result["evidence"]:
            trial = source[item["trial_id"]]
            self.assertEqual(trial["version"], item["version"])
            self.assertEqual(trial["channel"], item["channel"])
            self.assertEqual(item["prior_free"], bool(item["prior_free_id"]))
            for field, kind in (
                ("first_purchase_id", "purchase"),
                ("refund_id", "refund"),
                ("prior_free_id", "free_use"),
                ("failed_use_id", "failed_use"),
            ):
                if item[field] is not None:
                    event = source[item[field]]
                    self.assertEqual(event["event"], kind)
                    self.assertEqual(event["account_id"], trial["account_id"])
        lines = raw.splitlines()
        reordered = "\n".join([lines[0], *reversed(lines[1:])])
        self.assertEqual(result, analyze(reordered, as_of=AS_OF))

    def test_snapshot_is_exclusive_and_maturity_inclusive(self):
        out = run_events(
            TRIAL,
            "P,a,2026-05-31T23:59:59Z,purchase,,",
            "R,a,2026-06-01T00:00:00Z,refund,,",
            "T2,b,2026-05-25T00:00:01Z,trial,v2,direct",
            "P2,b,2026-05-25T00:00:02Z,purchase,,",
        )
        self.assertEqual(out["checks"]["future_events"], 1)
        self.assertEqual(out["checks"]["immature_accounts"], 1)
        (row,) = out["versions"]
        self.assertEqual(
            (row["accounts"], row["payers"], row["refunded_payers"]), (1, 1, 0)
        )
        self.assertIsNone(out["comparison"])
        self.assertIsNone(row["failures_per_100"])

    def test_day_seven_and_later_uses_and_purchases_are_excluded(self):
        (row,) = run_events(
            TRIAL,
            "F,a,2026-05-25T00:00:00Z,free_use,,",
            "U,a,2026-05-25T00:00:00Z,use,,",
            "X,a,2026-06-01T00:00:00Z,failed_use,,",
            "P,a,2026-06-01T00:00:00Z,purchase,,",
            cutoff="2026-06-02T00:00:00+00:00",
        )["versions"]
        self.assertEqual((row["payers"], row["prior_free_accounts"]), (0, 0))
        self.assertEqual((row["uses"], row["failures"]), (1, 0))
        self.assertIsNone(row["refund_rate"])

    def test_first_assignment_and_account_grain(self):
        out = run_events(
            "T2,a,2026-05-25T00:01:00Z,trial,v2,partner",
            TRIAL,
            TRIAL,
            "F,a,2026-05-24T23:59:59Z,free_use,,",
            "P2,a,2026-05-25T01:00:00Z,purchase,,",
            "Z,a,2026-05-25T00:00:00Z,purchase,,",
            "R1,a,2026-05-26T00:01:00Z,refund,,",
            "R2,a,2026-05-27T00:01:00Z,refund,,",
            "U,a,2026-05-25T00:01:01Z,failed_use,,",
            "U,a,2026-05-25T00:01:01Z,failed_use,,",
        )
        (row,) = out["versions"]
        self.assertEqual(row["version"], "v1")
        self.assertEqual(
            (row["accounts"], row["payers"], row["refunded_payers"]), (1, 1, 1)
        )
        self.assertEqual((row["uses"], row["failures_per_100"]), (1, 100))
        self.assertEqual(out["evidence"][0]["first_purchase_id"], "Z")
        self.assertTrue(out["evidence"][0]["prior_free"])
        self.assertEqual(out["checks"]["duplicate_rows"], 2)

    def test_switches_count_accounts_once_inside_first_window(self):
        out = run_events(
            TRIAL,
            "T2,a,2026-05-26T00:00:00Z,trial,v1,partner",
            "T3,a,2026-06-01T00:00:00Z,trial,v2,direct",
            "T4,b,2026-05-25T00:00:00Z,trial,v1,direct",
            "T5,b,2026-05-26T00:00:00Z,trial,v2,partner",
            "T6,b,2026-05-27T00:00:00Z,trial,v2,partner",
            cutoff="2026-06-02T00:00:00Z",
        )
        self.assertEqual(out["checks"]["repeated_trials"], 4)
        self.assertEqual(out["checks"]["version_switches"], 1)
        (row,) = out["strata"]
        self.assertEqual(
            (row["accounts"], row["channel"], row["version"]), (2, "direct", "v1")
        )

    def test_insufficient_support_does_not_produce_adjusted_effects(self):
        for channel in ["direct", "partner"]:
            with self.subTest(channel=channel):
                out = run_events(TRIAL, f"V,b,2026-05-25T00:00:00Z,trial,v2,{channel}")
                c = out["comparison"]
                self.assertFalse(c["comparable"])
                self.assertIsNone(c["standardized_delta_pp"])
                self.assertIsNone(c["mix_pp"])
                self.assertIn("sparse_strata", c["flags"])
                self.assertIn("missing_usage", c["flags"])
                self.assertIsNone(c["refund_delta_pp"])
                self.assertEqual("unmatched_strata" in c["flags"], channel == "partner")

    def test_invalid_and_conflicting_rows(self):
        invalid = [
            ("T,a,2026-05-25T00:00:01Z,trial,v1,direct", "conflicting event_id"),
            ("T2,a,2026-05-25T00:00:00Z,trial,v2,direct", "conflicting assignments"),
            ("P,a,2026-05-24T00:00:00Z,purchase,,", "purchase before"),
            ("R,a,2026-05-26T00:00:00Z,refund,,", "refund without"),
            ("X,a,2026-05-26T00:00:00Z,use,v1,direct", "only trials"),
            ("X,a,2026-05-32T00:00:00Z,use,,", "valid UTC"),
            ("X,a,2026-05-25T00:00:00+01:00,use,,", "valid UTC"),
            ("X,a,2026-05-25T01:00:00Z,signup,,", "unknown event"),
            ("X,a,2026-05-25T01:00:00Z,trial,v2,", "requires"),
            ("X,a,2026-05-25T01:00:00Z,use", "six columns"),
        ]
        for row, message in invalid:
            with self.subTest(row=row), self.assertRaisesRegex(ValueError, message):
                run_events(TRIAL, row)
        with self.assertRaisesRegex(ValueError, "seven complete days"):
            run_events(TRIAL, cutoff="2026-05-31T23:59:59Z")
        with self.assertRaisesRegex(ValueError, "header"):
            analyze("a,b,c", as_of=AS_OF)


if __name__ == "__main__":
    unittest.main()
