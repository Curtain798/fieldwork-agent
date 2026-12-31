import json
import unittest
from html import escape
from html.parser import HTMLParser

from fieldwork.agent import PROMPTS, investigate
from fieldwork.report import render


class Inspector(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.tags = set()
        self.attributes = []
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        self.tags.add(tag)
        self.attributes.extend(k for k, _ in attrs)


class PrintableReports(unittest.TestCase):
    def test_demo_languages_are_offline_and_deterministic(self):
        for case, questions in PROMPTS.items():
            for pair in questions:
                for lang, q in zip(("zh", "en"), pair):
                    with self.subTest(case=case, lang=lang, question=q):
                        result = investigate(q, case=case, lang=lang)
                        snapshot = json.dumps(result, sort_keys=True)
                        html = render(result)
                        self.assertEqual(snapshot, json.dumps(result, sort_keys=True))
                        self.assertEqual(html, render(json.loads(snapshot)))
                        code = "zh-CN" if lang == "zh" else "en"
                        self.assertIn(f'<html lang="{code}">', html)
                        self.assertIn(escape(result["answer"]), html)
                        self.assertIn(escape(q), html)
                        self.assertIn("@media print", html)
                        parsed = Inspector(html)
                        self.assertFalse(
                            parsed.tags & {"script", "iframe", "link", "object", "img"}
                        )
                        self.assertFalse(
                            set(parsed.attributes) & {"src", "href", "action"}
                        )
                        for step in result["trace"]:
                            self.assertIn(escape(step["tool"]), html)
                        for source in result["sources"]:
                            self.assertIn(source["sha256"], html)
                        for todo in result["next"]:
                            self.assertIn(escape(todo), html)

    def test_trials_show_witnesses_strata_and_quality(self):
        html = render(investigate("Should we roll back?", case="trials", lang="en"))
        for fragment in (
            "v1 / direct / Yes",
            "20 / 40",
            "4 / 200",
            "14 / 200",
            "E0002",
            "E0003",
            "E0005",
            "E0006",
            "eligible_accounts = 200",
            "2026-06-01T00:00:00Z",
            "width:37.0000%",
            "Next steps",
        ):
            self.assertIn(fragment, html)

    def test_funnel_labels_scenario_and_every_sample_record(self):
        result = investigate("调回原有客群占比呢？", case="funnel")
        html = render(result)
        self.assertIn("假设情景", html)
        self.assertIn("51.67%", html)
        self.assertIn("90 / 200", html)
        self.assertIn("exact_reconciliation = True", html)
        for segment in result["data"]["segments"]:
            for row_id in segment["base_ids"] + segment["comp_ids"]:
                self.assertIn(row_id, html)

    def test_document_traces_cells_with_and_without_source(self):
        result = investigate(
            "What does 150 mean in the report?", case="document", lang="en"
        )
        html = render(result)
        for fragment in (
            "150,000 USD",
            "Revenue (USD thousands)",
            "p1-t1-r3-c2",
            "p1-t1-r1-c2",
            "Page 1",
            "matches the recorded digest",
        ):
            self.assertIn(fragment, html)
        result["data"]["source_verified"] = False
        result["data"]["warnings"] = ["Line <unconfirmed>"]
        html = render(result)
        self.assertIn("Original PDF unverified", html)
        self.assertIn("Line &lt;unconfirmed&gt;", html)
        self.assertNotIn("matches the recorded digest", html)
        claim = render(investigate("Q2 的收入为什么增加？", case="document"))
        self.assertIn("p1-l20", claim)
        self.assertIn("未独立验证因果关系", claim)

    def test_no_fabricated_evidence_when_inputs_are_missing(self):
        refusal = render(
            investigate(
                "Can this PDF explain visitor conversion?", case="document", lang="en"
            )
        )
        self.assertIn("Insufficient evidence", refusal)
        self.assertNotIn("<table", refusal)
        self.assertNotIn("SHA-256", refusal)
        error = render(
            {"error": "No denominators <left>", "metrics": [{"value": "99%"}]}
        )
        self.assertIn("No denominators &lt;left&gt;", error)
        self.assertNotIn("99%", error)
        self.assertIn("No result available", render({}))
        with self.assertRaises(ValueError):
            render(None)

    def test_untrusted_fields_are_only_text(self):
        attack = '"></title><img src=x onerror=alert(1)><script>doSomething()</script>&'
        result = investigate("Did both groups improve?", case="funnel", lang="en")
        result.update(title=attack, question=attack, answer=attack, planner=attack)
        result["findings"][0]["cite"] = attack
        result["data"]["segments"][0]["segment"] = attack
        result["data"]["segments"][0]["base_ids"] = [attack]
        result["trace"][0]["note"] = attack
        result["sources"][0]["name"] = attack
        html = render(result)
        self.assertGreaterEqual(html.count(escape(attack)), 9)
        parsed = Inspector(html)
        self.assertFalse(parsed.tags & {"script", "img"})
        self.assertNotIn("onerror", parsed.attributes)


if __name__ == "__main__":
    unittest.main()
