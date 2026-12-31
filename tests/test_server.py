"""Check the browser contract over temporary loopback sockets."""

import http.client
import io
import json
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from fieldwork import agent
from fieldwork.server import LocalServer, serve


ROOT = Path(__file__).resolve().parents[1]


class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = LocalServer(0)
        cls.worker = threading.Thread(
            target=cls.server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True
        )
        cls.worker.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.worker.join(timeout=5)
        cls.server.server_close()

    def request(self, path, method="GET", body=None, headers=None, expected=200):
        conn = http.client.HTTPConnection(
            "127.0.0.1", self.server.server_port, timeout=10
        )
        try:
            conn.request(method, path, body=body, headers=headers or {})
            reply = conn.getresponse()
            data = reply.read()
            self.assertEqual(reply.status, expected, data[:200])
            self.assertEqual(reply.headers["Cache-Control"], "no-store")
            self.assertEqual(reply.headers["X-Content-Type-Options"], "nosniff")
            self.assertNotIn("Access-Control-Allow-Origin", reply.headers)
            if expected >= 400:
                self.assertEqual(set(json.loads(data)), {"error"})
                self.assertTrue(json.loads(data)["error"])
            return reply.headers, data
        finally:
            conn.close()

    def post(self, payload, path="/api/ask", expected=200, headers=None):
        fields = {
            "Content-Type": "application/json; charset=UTF-8",
            "Origin": self.server.origin,
            "Sec-Fetch-Site": "same-origin",
            **(headers or {}),
        }
        raw = (
            payload
            if isinstance(payload, bytes)
            else json.dumps(payload, ensure_ascii=False).encode()
        )
        return self.request(path, "POST", raw, fields, expected)

    def test_config_exposes_prompts_without_model_identifier(self):
        self.assertEqual(self.server.server_address[0], "127.0.0.1")
        with patch.object(self.server, "model", "local-test-model"):
            headers, data = self.request("/api/config")
        self.assertEqual(headers.get_content_type(), "application/json")
        obj = json.loads(data)
        self.assertEqual(set(obj), {"prompts", "cutoff", "model"})
        self.assertTrue(obj["model"])
        self.assertNotIn(b"local-test-model", data)
        self.assertEqual(obj["cutoff"], agent.DEFAULT_CUTOFF)
        self.assertEqual(obj["prompts"], json.loads(json.dumps(agent.PROMPTS)))

    def test_browser_opens_bound_port_and_quits_cleanly(self):
        capture = io.StringIO()
        with (
            patch.object(LocalServer, "serve_forever", side_effect=KeyboardInterrupt),
            patch("fieldwork.server.webbrowser.open") as launch,
            redirect_stdout(capture),
        ):
            serve(0, open_browser=True)
        launch.assert_called_once()
        url = launch.call_args.args[0]
        self.assertRegex(url, r"^http://127\.0\.0\.1:[1-9][0-9]+/$")
        self.assertIn(url, capture.getvalue())

    def test_web_assets(self):
        for path in ("/", "/index.html", "/style.css", "/app.js"):
            with self.subTest(path=path):
                headers, data = self.request(path)
                self.assertIn(
                    "frame-ancestors 'none'", headers["Content-Security-Policy"]
                )
                self.assertEqual(
                    data, (ROOT / "web" / (path[1:] or "index.html")).read_bytes()
                )

    def test_sample_downloads(self):
        for name in (
            "trials.csv",
            "funnel.csv",
            "funnel.evidence.json",
            "quarterly-brief.pdf",
            "quarterly.evidence.json",
        ):
            with self.subTest(name=name):
                path = "/examples/" + name
                headers, data = self.request(path)
                self.assertEqual(headers.get_filename(), name)
                self.assertEqual(data, (ROOT / "examples" / name).read_bytes())
                meta, empty = self.request(path, method="HEAD")
                self.assertEqual(empty, b"")
                self.assertEqual(int(meta["Content-Length"]), len(data))

    def test_only_declared_routes_are_served(self):
        for path in (
            "/README.md",
            "/examples/",
            "/examples/unlisted.csv",
            "/api/ask",
            "/web/app.js",
        ):
            with self.subTest(path=path):
                self.request(path, expected=404)
        self.post({"question": "hello"}, path="/api/config", expected=404)

    def test_demo_answers_match_direct_calls(self):
        for case, prompts in agent.PROMPTS.items():
            for lang, question in zip(("zh", "en"), prompts[0]):
                payload = dict(case=case, question=question, lang=lang)
                with self.subTest(case=case, lang=lang):
                    _, data = self.post(payload)
                    self.assertEqual(json.loads(data), agent.investigate(**payload))

    def test_only_the_server_configures_the_model(self):
        with (
            patch.object(self.server, "model", "test-model"),
            patch.object(
                agent, "investigate", return_value={"case": "funnel"}
            ) as investigate,
        ):
            self.post({"question": "conversion", "model": "override"}, expected=400)
            self.post({"question": "conversion"})
        investigate.assert_called_once_with(question="conversion", model="test-model")

    def test_concurrent_submissions_have_independent_results(self):
        def analyze_batch(n):
            text = f"row_id,period,segment,visitors,conversions\na,before,A,10,1\nb,after,A,10,{n}\n"
            _, data = self.post(
                {"question": "conversion", "case": "funnel", "text": text}
            )
            return json.loads(data)["data"]["periods"]["comparison"]["conversions"]

        with ThreadPoolExecutor(max_workers=3) as workers:
            self.assertEqual(
                list(workers.map(analyze_batch, range(11))), list(range(11))
            )

    def test_custom_input_and_optional_nulls(self):
        text = "row_id,period,segment,visitors,conversions\na,p1,A,12,6\nb,p2,A,8,2\n"
        _, data = self.post(
            {
                "case": "funnel",
                "question": "转化率发生什么变化？",
                "text": text,
                "baseline": "p1",
                "compare": "p2",
                "audit": None,
                "as_of": None,
            }
        )
        result = json.loads(data)
        self.assertFalse(result["demo"])
        self.assertEqual(result["data"]["effects"]["change_pp"], -25)
        self.assertEqual(len(result["sources"]), 1)
        self.post(
            {"case": "funnel", "question": "转化率变化", "text": ""}, expected=400
        )

    def test_report_is_utf8_html_attachment(self):
        headers, data = self.post(
            {"question": "转化率降了多少？", "case": "funnel"}, "/api/report"
        )
        self.assertEqual(headers.get_content_type(), "text/html")
        self.assertEqual(headers.get_content_charset(), "utf-8")
        self.assertEqual(headers.get_content_disposition(), "attachment")
        self.assertEqual(headers.get_filename(), "fieldwork.html")
        self.assertIn("45%", data.decode("utf-8"))
        self.assertIn("21%", data.decode("utf-8"))

    def test_bad_json_or_invalid_fields(self):
        for payload in (
            b"{}",
            b"not valid",
            b'{"question":"one","question":"two"}',
            b'{"question":"\\ud800"}',
            b'{"question":"\xff"}',
            [],
            {"question": None},
            {"question": "a", "lang": None},
            {"question": "a", "case": False},
            {"question": "a", "as_of": []},
            {"question": "a", "audit": {}},
            {"question": "a", "model": "other"},
            {"question": "a", "source": "file.pdf"},
        ):
            with self.subTest(payload=payload):
                self.post(payload, expected=400)
        self.post({}, headers={"Content-Type": "text/plain"}, expected=415)

    def test_body_limits_are_in_bytes(self):
        self.post(
            {"question": "x", "text": "中" * (agent.LIMIT // 3 + 1)}, expected=413
        )
        self.post(b"", headers={"Content-Length": "10000001"}, expected=413)
        self.post(b"", headers={"Content-Length": "-1"}, expected=400)

    def test_loopback_origin_is_required_when_present(self):
        self.request("/api/config", headers={"Host": "other.invalid"}, expected=403)
        for fields in (
            {"Origin": "https://other.invalid"},
            {"Origin": "null"},
            {"Sec-Fetch-Site": "cross-site"},
        ):
            with self.subTest(fields=fields):
                self.post({"question": "x"}, headers=fields, expected=403)
        # Ordinary clients without browser-origin headers may call the API locally.
        self.request(
            "/api/ask",
            "POST",
            b'{"question":"conversion"}',
            {"Content-Type": "application/json"},
        )

    def test_no_request_logging_or_internal_error_details(self):
        captured = io.StringIO()
        with redirect_stderr(captured), redirect_stdout(captured):
            self.request("/private-marker", expected=404)
            with patch.object(
                agent, "investigate", side_effect=RuntimeError("private-marker")
            ):
                _, data = self.post({"question": "private-marker"}, expected=500)
        self.assertNotIn("private-marker", captured.getvalue())
        self.assertNotIn(b"private-marker", data)


if __name__ == "__main__":
    unittest.main()
