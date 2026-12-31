"""Document lookups must respect the requested metric, unit, scale and period."""

import unittest

from fieldwork.agent import investigate


class DocumentIntentTests(unittest.TestCase):
    def test_revenue_level_cannot_answer_a_different_measure(self):
        for question in [
            "What was Q2 revenue growth?",
            "第二季度营收增长率是多少？",
            "What were Q2 costs of 150?",
            "报告中第二季度的成本是150吗？",
            "What does 150% mean in the report?",
            "报告中的１５０％是什么意思？",
            "Was Q2 revenue 150 million USD?",
            "第二季度收入是1.5亿美元吗？",
            "Was Q2 revenue 150 USD?",
            "Q2 收入是150美元吗？",
            "Q2 revenue in EUR",
            "第二季度的收入是15万元人民币吗？",
            "Q2 revenue 150 basis points",
            "报告中的150个百分点指什么？",
        ]:
            with self.subTest(question=question):
                result = investigate(question)
                self.assertEqual(result["status"], "insufficient")
                self.assertNotIn("selected", result)
                self.assertFalse(result["findings"])

    def test_equivalent_scales_and_real_percentage(self):
        for question, expected in [
            ("Q2 revenue 0.15 million USD", "f5"),
            ("Q2 收入是15万美元吗？", "f5"),
            ("Q2 revenue 150 thousand USD", "f5"),
            ("Q2 收入是150千美元吗？", "f5"),
            ("What is the unit of 150 in the report?", "f5"),
            ("报告中150的单位？", "f5"),
            ("What does 3% mean in the report?", "f16"),
            ("报告中百分之3是什么？", "f16"),
        ]:
            with self.subTest(question=question):
                result = investigate(question)
                self.assertEqual(
                    (result["status"], result["selected"]), ("observed", expected)
                )

    def test_four_digit_amount_is_not_always_a_year(self):
        for question in (
            "What does 2000 mean in the report?",
            "报告中2000是什么意思？",
            "What does 2,000 mean in the report?",
            "报告中的２０００笔订单呢？",
        ):
            with self.subTest(question=question):
                result = investigate(question)
                (fact,) = (
                    f for f in result["data"]["facts"] if f["id"] == result["selected"]
                )
                self.assertEqual(
                    (fact["value"], fact["unit"], fact["period"]),
                    (2000, "orders", "Q1 2025"),
                )
        for question in ("What were orders in 2000?", "2000年订单是多少？"):
            with self.subTest(question=question):
                self.assertEqual(investigate(question)["status"], "insufficient")
