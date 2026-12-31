"""Bilingual observation lookup over the actual exported chart fields."""

import json
import unittest
from copy import deepcopy
from pathlib import Path

from fieldwork.agent import PROMPTS, _fact_candidates, investigate
from fieldwork.document import analyze


EXPORT = Path(__file__).resolve().parents[1] / "examples" / "quarterly.evidence.json"
ROWS = analyze(json.loads(EXPORT.read_text("utf-8")))["facts"]


class LookupTests(unittest.TestCase):
    def test_bilingual_document_examples(self):
        expected = [("f5", "observed"), ("f5", "insufficient"), ("f9", "observed")]
        for (fact_id, status), prompts in zip(expected, PROMPTS["document"]):
            for lang, prompt in zip(("zh", "en"), prompts):
                with self.subTest(prompt=prompt):
                    answer = investigate(prompt, case="document", lang=lang)
                    self.assertEqual(
                        (answer["selected"], answer["status"]), (fact_id, status)
                    )
                    self.assertFalse(answer["causal"])

    def test_time_location_and_value_queries(self):
        original = deepcopy(ROWS)
        for question, fact_id in [
            ("报告中的150是多少钱？", "f5"),
            ("报告中的１５０，０００美元", "f5"),
            ("2025年第二季度营收", "f5"),
            ("2025年第3季度订单", "f9"),
            ("第2页，2024年投诉率", "f14"),
            ("2025年投诉率是多少", "f16"),
            ("第1页表1第3行第2列", "f5"),
            ("Page 1, table 1, row 3, column 2", "f5"),
            ("orders in Q3 2025.", "f9"),
            ("USD 150,000", "f5"),
            ("2,000 orders", "f3"),
        ]:
            with self.subTest(question=question):
                self.assertEqual(
                    [f["id"] for f in _fact_candidates(ROWS, question)], [fact_id]
                )
        self.assertEqual(ROWS, original)

    def test_incompatible_constraints_never_fall_back_to_another_fact(self):
        for question in (
            "page 2 revenue 150",
            "第1页投诉率是多少",
            "2023年投诉率",
            "Q5 revenue",
            "Q1 revenue 150",
            "Revenue -150",
            "Q2 orders 2401",
        ):
            with self.subTest(question=question):
                self.assertEqual(_fact_candidates(ROWS, question), [])

    def test_period_alone_preserves_ambiguity(self):
        matches = _fact_candidates(ROWS, "Q2 2025")
        self.assertEqual({f["metric"] for f in matches}, {"Revenue", "Orders"})


if __name__ == "__main__":
    unittest.main()
