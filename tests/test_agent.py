"""Integration checks for source selection, decisions, CLI and optional offline routing."""

import hashlib
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from fieldwork.__main__ import main
from fieldwork.agent import DEFAULT_CUTOFF, EXAMPLES, PROMPTS, investigate
from fieldwork.planner import plan


CUSTOM = (
    "row_id,period,segment,visitors,conversions\n"
    "private01,before,Local,10,2\nprivate02,after,Local,10,6\n"
)


def example(name):
    return (EXAMPLES / name).read_bytes().decode()


class InvestigationTests(unittest.TestCase):
    def test_empty_total_is_distinct_from_an_empty_segment(self):
        for q in ("如果整期访客为零？", "What if there are 0 visitors?"):
            self.assertEqual(plan(q).intent, "undefined_rate")
        for q in (
            "如果回访客为零？",
            "What if there are 20 visitors?",
            "no returning visitors",
        ):
            self.assertNotEqual(plan(q).intent, "undefined_rate")

    def test_every_bilingual_prompt_auto_and_explicit(self):
        expected = {
            "trials": [
                ("rollout", "review"),
                ("strata", "observed"),
                ("quality", "review"),
                ("cause", "insufficient"),
            ],
            "funnel": [
                ("change", "observed"),
                ("segments", "observed"),
                ("counterfactual", "scenario"),
                ("cause", "insufficient"),
            ],
            "document": [
                ("amount", "observed"),
                ("statement", "insufficient"),
                ("amount", "observed"),
                ("conflict", "insufficient"),
            ],
        }
        self.assertEqual(PROMPTS.keys(), expected.keys())
        for case, outcomes in expected.items():
            for pair, outcome in zip(PROMPTS[case], outcomes, strict=True):
                for lang, q in zip(("zh", "en"), pair, strict=True):
                    with self.subTest(question=q):
                        route = plan(q)
                        self.assertEqual(route.intent, outcome[0])
                        if route.intent != "conflict":
                            self.assertEqual(route.case, case)
                        result = investigate(q, case=case, lang=lang)
                        self.assertEqual((result["intent"], result["status"]), outcome)
                        self.assertEqual(result["lang"], lang)
                        self.assertTrue(result["demo"])
                        self.assertFalse(result["causal"])

    def test_aggregate_decline_despite_both_groups_improving(self):
        data = investigate("How much did conversion change?")["data"]
        periods = data["periods"]
        self.assertEqual(periods["baseline"]["rate"], 90 / 200)
        self.assertEqual(periods["comparison"]["rate"], 42 / 200)
        self.assertEqual(data["effects"]["change_pp"], -24)
        self.assertAlmostEqual(data["effects"]["within_pp"], 16 / 3)
        self.assertAlmostEqual(data["effects"]["mix_pp"], -88 / 3)
        self.assertTrue(data["checks"]["strict_simpson_reversal"])
        groups = {
            r["segment"]: (r["base_rate"], r["comp_rate"]) for r in data["segments"]
        }
        self.assertEqual(groups, {"New": (0.1, 24 / 180), "Returning": (0.8, 0.9)})

    def test_rollout_review_keeps_quality_and_mix_separate(self):
        result = investigate("试用转付费率下降了，要回滚吗？")
        comparison = result["data"]["comparison"]
        self.assertEqual(comparison["delta_pp"], -5)
        self.assertEqual(comparison["standardized_delta_pp"], 7)
        self.assertEqual(comparison["mix_pp"], -12)
        self.assertEqual(comparison["reliability_delta_pp"], 5)
        self.assertGreater(comparison["refund_delta_pp"], 0)
        self.assertEqual(result["status"], "review")
        self.assertFalse(comparison["causal"])

    def test_hypothetical_shares_never_replace_observations(self):
        for q, returning in [
            ("调回原有客群占比呢？", 0.5),
            ("如果回访客占比是０％呢？", 0),
            ("What if returning share were 100%?", 1),
            ("What if returning share were .5%?", 0.005),
            ("What if the New share were 25%?", 0.75),
            ("What if returning share were 40%?", 0.4),
        ]:
            with self.subTest(question=q):
                result = investigate(q)
                self.assertEqual(result["status"], "scenario")
                expected = returning * 0.9 + (1 - returning) * 24 / 180
                self.assertAlmostEqual(result["scenario"]["rate"], expected)
                self.assertEqual(result["data"]["periods"]["comparison"]["rate"], 0.21)

    def test_invalid_share_ambiguous_group_and_empty_denominator(self):
        for value in ("-5%", "101%", "30% or 40%"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                investigate(f"What if returning share were {value}?")
        ambiguous = investigate("What if share were 25%?")
        self.assertEqual(ambiguous["status"], "insufficient")
        self.assertNotIn("scenario", ambiguous)
        with self.assertRaises(ValueError):
            investigate("conversion", case="funnel", text=CUSTOM.replace("10,6", "0,0"))

    def test_report_amount_is_traceable_to_the_verified_source(self):
        result = investigate("报告中的 150 是多少钱？")
        self.assertTrue(result["data"]["source_verified"])
        fact = next(f for f in result["data"]["facts"] if f["id"] == result["selected"])
        self.assertEqual(
            (fact["raw"], fact["scale"], fact["value"], fact["unit"]),
            ("150", 1000, 150000, "USD"),
        )
        self.assertEqual(fact["source_id"], "p1-t1-r3-c2")
        self.assertIn(fact["source_id"], [r["cite"] for r in result["findings"]])

    def test_refusal_precedes_any_source_access(self):
        with patch.object(
            Path, "read_bytes", side_effect=AssertionError("Unexpected demo data")
        ):
            for q, case, intent in [
                ("Can this PDF explain visitor conversion?", "auto", "conflict"),
                (
                    "Can returning visitors explain trial conversion?",
                    "auto",
                    "conflict",
                ),
                ("Q2 revenue", "funnel", "wrong_source"),
                ("天气如何？", "auto", "unknown"),
            ]:
                with self.subTest(question=q):
                    result = investigate(q, case=case)
                    self.assertEqual(
                        (result["intent"], result["status"]), (intent, "insufficient")
                    )
                    self.assertFalse(result["sources"])
                    self.assertFalse(result["data"])

    def test_uploads_never_supplemented_with_example_data(self):
        report = example("quarterly.evidence.json")
        events = example("trials.csv")
        with patch.object(
            Path, "read_bytes", side_effect=AssertionError("Unexpected demo data")
        ):
            result = investigate("conversion", case="funnel", text=CUSTOM)
            self.assertFalse(result["demo"])
            self.assertEqual(result["data"]["effects"]["change_pp"], 40)
            self.assertEqual(
                [s["sha256"] for s in result["sources"]],
                [hashlib.sha256(CUSTOM.encode()).hexdigest()],
            )
            doc = investigate("150", case="document", text=report)
            self.assertFalse(doc["data"]["source_verified"])
            with self.assertRaises(ValueError):
                investigate("trial", case="trials", text=events)
            trial = investigate(
                "trial", case="trials", text=events, as_of=DEFAULT_CUTOFF
            )
            self.assertFalse(trial["demo"])

    def test_unscoped_mismatched_or_stale_companions_are_rejected(self):
        for args in [
            dict(text=CUSTOM),
            dict(case="funnel", audit="{}"),
            dict(case="funnel", text=CUSTOM, source=b"wrong"),
            dict(case="funnel", text=CUSTOM, audit=example("funnel.evidence.json")),
        ]:
            with self.subTest(keys=list(args)), self.assertRaises(ValueError):
                investigate("conversion", **args)
        with self.assertRaises(ValueError):
            investigate(
                "150",
                case="document",
                text=example("quarterly.evidence.json"),
                source=b"wrong",
            )

    def test_explicit_companions_verify_the_supplied_inputs(self):
        csv, audit = example("funnel.csv"), example("funnel.evidence.json")
        doc, pdf = (
            example("quarterly.evidence.json"),
            (EXAMPLES / "quarterly-brief.pdf").read_bytes(),
        )
        with patch.object(
            Path, "read_bytes", side_effect=AssertionError("Unexpected demo data")
        ):
            funnel = investigate("conversion", case="funnel", text=csv, audit=audit)
            report = investigate("150", case="document", text=doc, source=pdf)
        self.assertIn("funnel.verify", [step["tool"] for step in funnel["trace"]])
        self.assertTrue(report["data"]["source_verified"])
        for run in (funnel, report):
            self.assertFalse(run["demo"])
            self.assertEqual(len(run["sources"]), 2)


@patch("fieldwork.planner.http.client.HTTPConnection")
class ModelTests(unittest.TestCase):
    def test_model_selects_only_an_allowed_tool_without_receiving_csv(self, transport):
        conn = transport.return_value
        response = conn.getresponse.return_value
        response.status = 200
        response.read.return_value = json.dumps(
            {"message": {"content": '{"intent":"segments"}'}}
        ).encode()
        result = investigate("conversion", case="funnel", text=CUSTOM, model="test")
        self.assertEqual((result["planner"], result["intent"]), ("ollama", "segments"))
        self.assertEqual(result["data"]["effects"]["change_pp"], 40)
        self.assertEqual(transport.call_args.args[:2], ("127.0.0.1", 11434))
        method, path, body = conn.request.call_args.args[:3]
        self.assertEqual((method, path), ("POST", "/api/chat"))
        self.assertNotIn(b"private01", body)
        self.assertNotIn(
            "quality", json.loads(body)["format"]["properties"]["intent"]["enum"]
        )
        conn.close.assert_called_once()

    def test_invalid_selections_and_service_errors_use_rules(self, transport):
        conn = transport.return_value
        response = conn.getresponse.return_value
        response.status = 200

        def assert_fallback():
            route = plan("conversion", "funnel", "test")
            self.assertEqual((route.method, route.intent), ("rules-fallback", "change"))

        for content in (
            '{"intent":"quality"}',
            '{"intent":"segments","answer":"invented"}',
            '{"intent":"unknown"}',
            '{"intent":"counterfactual"}',
            "not JSON",
        ):
            with self.subTest(content=content):
                response.read.return_value = json.dumps(
                    {"message": {"content": content}}
                ).encode()
                assert_fallback()
        response.status = 503
        assert_fallback()
        conn.request.side_effect = OSError("offline")
        assert_fallback()

    def test_model_cannot_override_boundaries_or_numeric_inputs(self, transport):
        for q, intent in [
            ("Did marketing cause the drop in returning visitors?", "cause"),
            ("Can this PDF explain visitor conversion?", "conflict"),
            ("What if returning share were 40%?", "counterfactual"),
            ("How does the author explain Q2 revenue?", "statement"),
        ]:
            self.assertEqual(plan(q, model="test").intent, intent)
        self.assertEqual(
            plan("conversion", model="test-cloud").method, "rules-fallback"
        )
        transport.assert_not_called()


class CliTests(unittest.TestCase):
    def test_language_detection_and_explicit_override(self):
        for args, lang in [
            (["转化率变了吗？"], "zh"),
            (["conversion"], "en"),
            (["conversion", "--lang", "zh"], "zh"),
        ]:
            with self.subTest(args=args), redirect_stdout(io.StringIO()) as stdout:
                self.assertEqual(main(["ask", *args, "--format", "json"]), 0)
                self.assertEqual(json.loads(stdout.getvalue())["lang"], lang)

    def test_custom_periods_and_exclusive_output(self):
        with tempfile.TemporaryDirectory() as folder, redirect_stderr(io.StringIO()):
            src, out = Path(folder) / "input.csv", Path(folder) / "result.json"
            src.write_text(
                CUSTOM.replace("before", "A").replace("after", "B"), encoding="utf-8"
            )
            args = [
                "ask",
                "conversion",
                "--case",
                "funnel",
                "--input",
                str(src),
                "--baseline",
                "A",
                "--compare",
                "B",
                "--format",
                "json",
                "--out",
                str(out),
            ]
            self.assertEqual(main(args), 0)
            body = out.read_bytes()
            self.assertEqual(json.loads(body)["data"]["effects"]["change_pp"], 40)
            self.assertEqual(main([*args, "--lang", "zh"]), 2)
            self.assertEqual(out.read_bytes(), body)

    def test_invalid_options_and_input_errors(self):
        with redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as error:
                main(["ask", "conversion", "--case", "unsupported"])
            self.assertEqual(error.exception.code, 2)
            self.assertEqual(
                main(
                    [
                        "ask",
                        "trial",
                        "--case",
                        "trials",
                        "--input",
                        str(EXAMPLES / "trials.csv"),
                    ]
                ),
                2,
            )
