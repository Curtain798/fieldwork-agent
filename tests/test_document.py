"""Regression cases built from the unmodified PDF Atlas example export."""

import json
import unittest
from copy import deepcopy
from pathlib import Path

from fieldwork.document import analyze


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
EXPORT = json.loads((EXAMPLES / "quarterly.evidence.json").read_text("utf-8"))
PDF = (EXAMPLES / "quarterly-brief.pdf").read_bytes()


class DocumentTests(unittest.TestCase):
    def setUp(self):
        self.data = deepcopy(EXPORT)
        self.record = self.data["facts"][4]
        self.chart = self.data["charts"][0]
        self.point = self.chart["points"][1]
        self.table = self.data["pages"][0]["tables"][0]

    def test_exact_source_and_scale(self):
        report = analyze(self.data, source=PDF)
        self.assertTrue(report["source_verified"])
        self.assertEqual(self.data, EXPORT)
        self.assertEqual(len(report["facts"]), 8)
        revenue = report["facts"][1]
        self.assertEqual(
            (
                revenue["metric"],
                revenue["period"],
                revenue["header"],
                revenue["raw"],
                revenue["scale"],
                revenue["value"],
                revenue["unit"],
            ),
            (
                "Revenue",
                "Q2 2025",
                "Revenue (USD thousands)",
                "150",
                1000,
                150000,
                "USD",
            ),
        )
        self.assertEqual(
            (
                revenue["page"],
                revenue["table"],
                revenue["row"],
                revenue["column"],
                revenue["id"],
                revenue["source_id"],
                revenue["header_source_id"],
            ),
            (1, 1, 3, 2, "f5", "p1-t1-r3-c2", "p1-t1-r1-c2"),
        )
        self.assertEqual(report["facts"][4]["value"], 2400)
        json.dumps(report, allow_nan=False)

    def test_source_optional_and_mismatch_rejected(self):
        self.assertFalse(analyze(self.data)["source_verified"])
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            analyze(self.data, source=PDF + b"changed")

    def test_author_is_quoted_without_causal_verdict(self):
        (claim,) = analyze(self.data)["claims"]
        self.assertFalse(claim["causal"])
        self.assertEqual(claim["source_ids"], ["p1-l20"])
        self.assertEqual((claim["previous_fact_id"], claim["fact_id"]), ("f2", "f5"))
        self.assertIn("demand recovered", claim["quote"])

    def test_forged_chart_and_record_still_fail_arithmetic(self):
        for changes in (
            {"value": 150},
            {"value": 150, "scale": 1},
            {"value": True},
            {"value": float("nan")},
            {"unit": "AUD"},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                data = deepcopy(EXPORT)
                data["facts"][4].update(changes)
                data["charts"][0]["points"][1].update(changes)
                analyze(data)

    def test_cannot_substitute_different_period_or_header(self):
        for field, replacement in (
            ("label_source_id", "p1-t1-r2-c1"),
            ("header_source_id", "p1-t1-r1-c3"),
            ("source_id", "p1-t1-r99-c2"),
            ("page", 2),
        ):
            with self.subTest(field=field), self.assertRaises(ValueError):
                data = deepcopy(EXPORT)
                data["facts"][4][field] = data["charts"][0]["points"][1][field] = (
                    replacement
                )
                analyze(data)

    def test_changed_table_value(self):
        self.table["rows"][2][1] = "1,500"
        with self.assertRaisesRegex(ValueError, "mismatch"):
            analyze(self.data)

    def test_low_confidence_table_abstention(self):
        self.table.update(source="ocr", confidence=25.0)
        with self.assertRaises(ValueError):
            analyze(self.data)

    def test_nearby_percentage_cannot_change_year(self):
        complaints = analyze(self.data)["facts"][-2:]
        self.assertEqual(
            [(f["period"], f["value"], f["unit"], f["page"]) for f in complaints],
            [("2024年", 4, "%", 2), ("2025年", 3, "%", 2)],
        )
        first, second = self.data["charts"][2]["points"]
        first["label"], second["label"] = second["label"], first["label"]
        with self.assertRaisesRegex(ValueError, "narrative"):
            analyze(self.data)

    def test_wrong_subject_or_direction(self):
        for target in (
            "net revenue increased",
            "revenue fell",
            "revenue never increased",
        ):
            with self.subTest(target=target), self.assertRaises(ValueError):
                quote = f"Because demand recovered in Q2 2025, {target}."
                self.data["relations"][2].update(target=target, quote=quote)
                self.data["pages"][0]["lines"][19]["text"] = quote
                analyze(self.data)

    def test_broken_author_citation(self):
        self.data["connections"][0]["relation_source_ids"] = ["p1-l18"]
        with self.assertRaises(ValueError):
            analyze(self.data)

    def test_no_observations_means_no_inferred_facts(self):
        self.data.update(charts=[], connections=[], warnings=["Review this page."])
        result = analyze(self.data)
        self.assertEqual(result["facts"], [])
        self.assertEqual(result["claims"], [])
        self.assertEqual(result["warnings"], ["Review this page."])

    def test_malformed_or_unresolved_records(self):
        for changes in (
            {"schema_version": "v0"},
            {"page_count": 1},
            {"pages": [None]},
            {"charts": {}},
            {"facts": []},
            {"facts": self.data["facts"] * 2},
            {"connections": [{"chart_id": 7}]},
            {"sha256": "unknown"},
        ):
            with self.subTest(key=list(changes)), self.assertRaises(ValueError):
                analyze({**self.data, **changes})


if __name__ == "__main__":
    unittest.main()
