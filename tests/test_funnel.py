"""Executable invariants for the conversion and evidence tools."""

import hashlib
import json
import math
import random
import unittest
from fractions import Fraction
from pathlib import Path

from fieldwork.funnel import analyze, verify, what_if


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
SAMPLE = (EXAMPLES / "funnel.csv").read_bytes().decode("utf-8")
HEADER = "row_id,period,segment,visitors,conversions\n"


def upstream():
    return json.loads((EXAMPLES / "funnel.evidence.json").read_text("utf-8"))


class ConversionTests(unittest.TestCase):
    def test_six_rows_match_counts_and_hand_calculation(self):
        report = analyze(SAMPLE)
        periods = report["periods"]
        self.assertEqual(periods["baseline"]["rate"], 90 / 200)
        self.assertEqual(periods["comparison"]["rate"], 42 / 200)
        new, returning = report["segments"]
        self.assertEqual(new["comp_ids"], ["a02", "a03"])
        self.assertEqual(returning["base_ids"], ["b01", "b02"])
        self.assertEqual((new["base_rate"], new["comp_rate"]), (0.1, 24 / 180))
        self.assertEqual((returning["base_rate"], returning["comp_rate"]), (0.8, 0.9))
        self.assertEqual(report["effects"]["change_pp"], -24)
        self.assertEqual(report["effects"]["within_pp"], 16 / 3)
        self.assertEqual(report["effects"]["mix_pp"], -88 / 3)
        self.assertTrue(report["checks"]["strict_simpson_reversal"])
        self.assertEqual(report["counterfactual_rate"], 31 / 60)

    def test_scenarios_use_comparison_rates_and_fractional_weights(self):
        report = analyze(SAMPLE)
        for pct in range(101):
            expected = (Fraction(24, 180) * (100 - pct) + Fraction(18, 20) * pct) / 100
            self.assertEqual(what_if(report, "Returning", pct / 100), float(expected))
            self.assertEqual(what_if(report, "New", (100 - pct) / 100), float(expected))
        self.assertEqual(what_if(report, "Returning", Fraction(19, 46)), 0.45)
        self.assertEqual(
            report, analyze(SAMPLE)
        )  # A scenario never edits observations.

    def test_unknown_or_ambiguous_scenario_rejected(self):
        report = analyze(SAMPLE)
        for bad in (True, -0.1, 50, "0.5", math.nan, math.inf, None):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                what_if(report, "Returning", bad)
        with self.assertRaises(ValueError):
            what_if(report, "Unknown", 0.5)
        with self.assertRaises(ValueError):
            what_if(analyze(SAMPLE + "\nc,after,Other,10,1"), "Returning", 0.5)

    def test_undefined_rates_and_unobserved_segments_are_distinct(self):
        report = analyze(
            HEADER
            + "b,before,old,100,30\n"
            + "a,after,old,0,0\n"
            + "x,after,new,50,20\n"
            + "z,before,empty,0,0\n"
        )
        rows = {s["segment"]: s for s in report["segments"]}
        self.assertEqual(rows["old"]["status"], "exited")
        self.assertEqual(rows["old"]["comp_ids"], ["a"])
        self.assertIsNone(rows["old"]["comp_rate"])
        self.assertEqual(rows["old"]["entry_exit_pp"], -30)
        self.assertEqual(rows["new"]["status"], "entered")
        self.assertEqual(rows["new"]["base_ids"], [])
        self.assertIsNone(rows["new"]["base_rate"])
        self.assertEqual(rows["new"]["entry_exit_pp"], 40)
        self.assertEqual(rows["empty"]["status"], "inactive")
        self.assertEqual(report["effects"]["change_pp"], 10)
        self.assertIsNone(report["counterfactual_rate"])
        self.assertFalse(report["checks"]["strict_simpson_reversal"])
        json.dumps(report, allow_nan=False)

    def test_missing_rate_blocks_only_positive_hypothetical_traffic(self):
        report = analyze(HEADER + "x,before,X,10,2\ny,after,Y,10,1")
        self.assertEqual(what_if(report, "X", 0), 0.1)
        with self.assertRaisesRegex(ValueError, "undefined comparison rate"):
            what_if(report, "X", 0.01)

    def test_entering_segment_has_zero_baseline_share(self):
        report = analyze(HEADER + "x,before,A,100,10\ny,after,A,50,10\nz,after,B,50,0")
        self.assertEqual(report["counterfactual_rate"], 0.2)
        self.assertFalse(report["checks"]["strict_simpson_reversal"])

    def test_strict_reversal_excludes_ties_and_turnover(self):
        tied = SAMPLE.replace("a01,after,Returning,20,18", "a01,after,Returning,20,16")
        for text in (tied, SAMPLE + "\nx,before,Other,1,0"):
            self.assertFalse(analyze(text)["checks"]["strict_simpson_reversal"])
        inactive = SAMPLE + "\nx,before,Other,0,0"
        self.assertTrue(analyze(inactive)["checks"]["strict_simpson_reversal"])
        reverse = analyze(SAMPLE, baseline="after", compare="before")
        self.assertTrue(reverse["checks"]["strict_simpson_reversal"])

    def test_fraction_comparison_preserves_tiny_changes(self):
        # Both exported rates round to 1.0. The original integer counts differ.
        n = 2**60
        report = analyze(HEADER + f"a,before,A,{n},{n - 1}\nb,after,A,{n},{n}")
        self.assertEqual(report["effects"]["change_pp"], 100 / n)
        self.assertEqual(report["effects"]["within_pp"], 100 / n)

    def test_random_tables_reverse_and_reconcile(self):
        rng = random.Random(713)
        for iteration in range(60):
            rows = []
            totals = []
            for label in ("before", "after"):
                visitors = conversions = 0
                for i in range(6):
                    n = rng.randrange(1 if i == 0 else 0, 20)
                    c = rng.randrange(n + 1)
                    visitors += n
                    conversions += c
                    rows.append(f"{label}-{i},{label},group-{i},{n},{c}")
                totals.append(Fraction(conversions, visitors))
            rng.shuffle(rows)
            text = HEADER + "\n".join(rows)
            forward = analyze(text)
            reverse = analyze(text, baseline="after", compare="before")
            with self.subTest(iteration=iteration):
                delta = float(100 * (totals[1] - totals[0]))
                self.assertEqual(forward["effects"]["change_pp"], delta)
                self.assertAlmostEqual(
                    sum(s["change_pp"] for s in forward["segments"]), delta
                )
                for key, value in forward["effects"].items():
                    self.assertEqual(reverse["effects"][key], -value)


class InputTests(unittest.TestCase):
    def test_custom_periods_quoted_fields_bom_and_unselected_period(self):
        text = (
            "\ufeffsegment,row_id,period,visitors,conversions\r\n"
            '"x,y",d1,P1,10,2\r\n"x,y",d2,P2,20,3\r\nother,d3,P3,10,9\r\n'
        )
        report = analyze(text, baseline="P1", compare="P2")
        self.assertEqual(
            report["source"]["sha256"], hashlib.sha256(text.encode()).hexdigest()
        )
        self.assertEqual(report["source"]["input_rows"], 3)
        self.assertEqual([s["segment"] for s in report["segments"]], ["x,y"])
        self.assertEqual(report["effects"]["change_pp"], -5)

    def test_unusable_periods(self):
        with self.assertRaisesRegex(ValueError, "distinct"):
            analyze(SAMPLE, compare="before")
        with self.assertRaisesRegex(ValueError, "no input records"):
            analyze(SAMPLE, baseline="absent")
        with self.assertRaisesRegex(ValueError, "zero total visitors"):
            analyze(HEADER + "b,before,A,0,0\na,after,A,1,0")
        with self.assertRaisesRegex(ValueError, "SQLite"):
            analyze(SAMPLE + f"\nx,after,A,{2**63 - 1},0")

    def test_malformed_counts_headers_and_rows(self):
        bad_rows = (
            "b01,after,A,1,0",
            " b01 ,unselected,A,1,0",
            "z,after, ,1,0",
            "z,after,A,-1,0",
            "z,after,A,1,1.0",
            "z,after,A,2,3",
            "z,after,A,0,1",
            "z,after,A,1,0,extra",
            "z,after,A,1",
            "z,after,A,１２,1",
            'z,after,"A,1,0',
            f"z,after,A,{2**63},0",
        )
        for row in bad_rows:
            with self.subTest(row=row), self.assertRaises(ValueError):
                analyze(SAMPLE + "\n" + row)
        for bad in (
            b"",
            "",
            HEADER.replace("visitors", "segment"),
            SAMPLE.replace("row_id", "id"),
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                analyze(bad)


class EvidenceTests(unittest.TestCase):
    def test_matches_upstream_and_rejects_changed_input_bytes(self):
        report = analyze(SAMPLE)
        self.assertTrue(verify(upstream(), report))
        self.assertNotIn("sql_replay_agrees", report["checks"])
        with self.assertRaisesRegex(ValueError, "source.sha256"):
            verify(upstream(), analyze(SAMPLE + "\n"))

    def test_fails_closed_on_wrong_values_types_units_and_schema(self):
        report = analyze(SAMPLE)
        for path, replacement in (
            (("schema_version",), "unknown"),
            (("periods", "comparison", "rate"), 21),
            (("periods", "comparison", "conversions"), "42"),
            (("units", "effects"), "percent"),
            (("effects", "mix_pp"), math.nan),
            (("effects", "entry_exit_pp"), False),
            (("checks", "exact_reconciliation"), 1),
            (("checks", "sql_replay_agrees"), False),
            (("segments", 0, "base_rows"), True),
            (("segments", 1, "status"), "inactive"),
            (("segments",), []),
            (("source",), None),
            (("extra",), 0),
        ):
            evidence = upstream()
            target = evidence
            for key in path[:-1]:
                target = target[key]
            target[path[-1]] = replacement
            with self.subTest(path=path), self.assertRaises(ValueError):
                verify(evidence, report)
        evidence = upstream()
        del evidence["source"]["sha256"]
        with self.assertRaisesRegex(ValueError, "missing fields"):
            verify(evidence, report)


if __name__ == "__main__":
    unittest.main()
