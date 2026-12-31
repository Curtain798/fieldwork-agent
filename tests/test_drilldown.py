"""Ensure guardrails affect the decision and are visible in exports."""

import unittest

from fieldwork.agent import DEFAULT_CUTOFF, investigate
from fieldwork.report import render

BASIC = """event_id,account_id,at,event,version,channel
e1,a,2026-05-01T00:00:00Z,trial,v1,direct
e2,b,2026-05-15T00:00:00Z,trial,v2,direct
"""


class DrilldownTests(unittest.TestCase):
    def test_diagnostics_use_source_ids_and_note_sparse_refunds(self):
        result = investigate("Should we roll back?", lang="en")
        steps = [x["tool"] for x in result["trace"]]
        self.assertLess(
            steps.index("trials.guardrails"), steps.index("trials.inspect_failures")
        )
        self.assertLess(steps.index("trials.inspect_refunds"), steps.index("decision"))
        html = render(result)
        for term in ("1/40", "7/80", "E0315", "E0547", "E0681", "Fewer than 10"):
            self.assertIn(term, html)

    def test_no_activity_is_not_zero_failure_rate(self):
        result = investigate(
            "How did failures and refunds change?",
            lang="en",
            case="trials",
            text=BASIC,
            as_of=DEFAULT_CUTOFF,
        )
        self.assertEqual(result["status"], "insufficient")
        self.assertIn("missing denominator", result["answer"])
        self.assertFalse(
            any(x["tool"].startswith("trials.inspect") for x in result["trace"])
        )

    def test_missing_refunds_do_not_suppress_reliability_follow_up(self):
        extra = """e3,a,2026-05-01T01:00:00Z,use,,
e4,b,2026-05-15T01:00:00Z,failed_use,,
"""
        result = investigate(
            "每百次失败和退款如何？",
            case="trials",
            text=BASIC + extra,
            as_of=DEFAULT_CUTOFF,
        )
        self.assertEqual(result["status"], "insufficient")
        self.assertEqual(
            [x["metric"] for x in result["data"]["diagnostics"]["signals"]],
            ["failures"],
        )
        self.assertIn("分母", result["answer"])
