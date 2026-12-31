"""Distinguish changes to traffic shares from changes to observed rates."""

import unittest
from unittest.mock import patch

from fieldwork.agent import investigate


AB = """row_id,period,segment,visitors,conversions
1,before,A,30,3
2,before,B,10,5
3,after,A,10,2
4,after,B,10,8
"""


class MixScenarios(unittest.TestCase):
    def test_baseline_shares_are_explicit_and_differ_from_observed(self):
        for q in (
            "What if we held the original mix?",
            "调回原有客群占比呢？",
            "恢复基准期的客群构成",
        ):
            with self.subTest(question=q):
                result = investigate(q, case="funnel", text=AB)
                self.assertEqual(result["scenario"]["shares"], {"A": 0.75, "B": 0.25})
                self.assertAlmostEqual(result["scenario"]["rate"], 0.35)
                self.assertEqual(result["data"]["periods"]["comparison"]["rate"], 0.5)

    def test_rates_and_relative_changes_are_not_absolute_shares(self):
        for q in (
            "What if returning visitors converted at 40%?",
            "What if returning visitors converted at 40% with the original mix?",
            "What if the mix stayed the same but returning conversion reached 40%?",
            "What if returning share increased by 40%?",
            "What if returning share were 40% higher?",
            "如果回访客转化率为40%呢？",
            "如果保持原占比，回访客转化率改为40%呢？",
            "假设新客占比增加了20%",
        ):
            with self.subTest(question=q), patch("fieldwork.planner._ollama") as model:
                result = investigate(q, case="funnel", model="test")
                self.assertEqual(result["status"], "insufficient")
                self.assertNotIn("scenario", result)
                model.assert_not_called()

    def test_no_unstated_fallback_to_baseline(self):
        for q in (
            "What if there were no returning visitors?",
            "What if the mix changed?",
            "What if conversion stayed the same but the mix changed?",
            "如果转化率不变且新客占比变化？",
            "What if all visitors were new?",
            "如果只剩新客？",
            "如果回访客占比下降呢？",
        ):
            with self.subTest(question=q):
                result = investigate(q, case="funnel")
                self.assertEqual(result["status"], "insufficient")
                self.assertNotIn("scenario", result)

    def test_explicit_share_may_be_followed_by_a_conversion_question(self):
        for q in (
            "如果回访客占４０％，转化率是多少？",
            "如果新客占比为60%呢？",
            "如果回访客占比提高到40%呢？",
            "What if returning visitors were 40% of traffic?",
            "What would conversion be if returning share were 40%?",
            "What if returning visitors made up 40%?",
        ):
            with self.subTest(question=q):
                result = investigate(q)
                self.assertEqual(
                    result["scenario"]["shares"], {"New": 0.6, "Returning": 0.4}
                )
                self.assertAlmostEqual(result["scenario"]["rate"], 0.44)
                self.assertEqual(result["data"]["periods"]["comparison"]["rate"], 0.21)

    def test_short_codes_match_complete_names_not_articles(self):
        for q in (
            "What if B had a share of 40%?",
            "What if A had a 60% share?",
            "如果Ｂ组占比为40%？",
            "What if group a had a share of 60%?",
        ):
            with self.subTest(question=q):
                result = investigate(q, case="funnel", text=AB)
                self.assertEqual(result["scenario"]["shares"], {"A": 0.6, "B": 0.4})
                self.assertAlmostEqual(result["scenario"]["rate"], 0.44)

    def test_no_guess_from_substrings_or_unrecognized_names(self):
        for q in (
            "What if the share were 40%?",
            "What if AB had a share of 40%?",
            "What if C had a share of 50%?",
            "如果A和B的占比是40%呢？",
        ):
            with self.subTest(question=q):
                result = investigate(q, case="funnel", text=AB)
                self.assertEqual(result["status"], "insufficient")
                self.assertNotIn("scenario", result)

    def test_equal_split_and_explicit_endpoints(self):
        for q, a in (
            ("如果两组各占一半呢？", 0.5),
            ("如果两组各半？", 0.5),
            ("What if the mix were half and half?", 0.5),
            ("What if A had a share of 0%?", 0.0),
            ("如果A组占比是100%呢？", 1.0),
        ):
            with self.subTest(question=q):
                result = investigate(q, case="funnel", text=AB)
                shares = result["scenario"]["shares"]
                self.assertEqual(shares, {"A": a, "B": 1 - a})
                self.assertTrue(all(type(x) is float for x in shares.values()))

    def test_missing_rates_matter_only_when_assigned_traffic(self):
        data = AB.replace("4,after,B,10,8", "4,after,B,0,0")
        missing = investigate("What if B had a share of 40%?", case="funnel", text=data)
        self.assertEqual(missing["status"], "insufficient")
        self.assertNotIn("scenario", missing)
        valid = investigate("What if B had a share of 0%?", case="funnel", text=data)
        self.assertEqual(valid["scenario"]["rate"], 0.2)

    def test_one_share_cannot_determine_three_groups(self):
        data = AB + "5,after,C,10,5\n"
        missing = investigate("What if B had a share of 40%?", case="funnel", text=data)
        self.assertEqual(missing["status"], "insufficient")
        self.assertNotIn("scenario", missing)
        baseline = investigate(
            "What if we held the original mix?", case="funnel", text=data
        )
        self.assertEqual(
            baseline["scenario"]["shares"], {"A": 0.75, "B": 0.25, "C": 0.0}
        )
