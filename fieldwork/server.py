"""Serve the local investigation desk. No directory browsing or upload storage."""

from __future__ import annotations

import json
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import agent


_ROOT = Path(__file__).resolve().parents[1]
_WEB = {
    "/": ("index.html", "text/html"),
    "/index.html": ("index.html", "text/html"),
    "/style.css": ("style.css", "text/css"),
    "/app.js": ("app.js", "text/javascript"),
}
_EXAMPLES = {
    "funnel.csv": "text/csv",
    "funnel.evidence.json": "application/json",
    "quarterly-brief.pdf": "application/pdf",
    "quarterly.evidence.json": "application/json",
    "trials.csv": "text/csv",
}
_OPTIONAL = {"text", "audit", "baseline", "compare", "as_of"}
_FIELDS = {"question", "case", "lang"} | _OPTIONAL
_MAX_BODY = 10_000_000
_CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; font-src 'self'; connect-src 'self'; "
    "frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
)


class LocalServer(ThreadingHTTPServer):
    """Use port 0 for a temporary OS-assigned loopback port."""

    def __init__(self, port=8765, *, model=None):
        if type(port) is not int or not 0 <= port <= 65535:
            raise ValueError("Port must be an integer from 0 to 65535.")
        super().__init__(("127.0.0.1", port), _Handler)
        self.model = model
        self.host = f"127.0.0.1:{self.server_port}"
        self.origin = "http://" + ("127.0.0.1" if self.server_port == 80 else self.host)

    def handle_error(self, request, client_address):
        # Avoid printing tracebacks containing request content on disconnects.
        print("A local connection closed unexpectedly.", flush=True)


class _Handler(BaseHTTPRequestHandler):
    server_version = "Fieldwork"
    sys_version = ""
    timeout = 15

    def log_message(self, format, *args):
        # In particular, never log URLs, questions, uploaded data or filenames.
        pass

    def _send(self, status, body, mime, filename=None):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Content-Security-Policy", _CSP)
        if filename:
            self.send_header(
                "Content-Disposition", f'attachment; filename="{filename}"'
            )
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, data, status=200):
        body = json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8")
        self._send(status, body, "application/json; charset=utf-8")

    def send_error(self, code, message=None, explain=None):
        # The base handler may include fragments of the request in its errors.
        self._json({"error": self.responses.get(code, ("Request rejected",))[0]}, code)

    def _local(self):
        hosts = self.headers.get_all("Host", [])
        allowed = [[self.server.host]]
        if self.server.server_port == 80:
            allowed.append(["127.0.0.1"])
        origins = self.headers.get_all("Origin", [])
        site = self.headers.get_all("Sec-Fetch-Site", [])
        if (
            hosts not in allowed
            or origins not in ([], [self.server.origin])
            or site not in ([], ["same-origin"], ["none"])
        ):
            self.send_error(403)
            return False
        return True

    def do_GET(self):
        if not self._local():
            return
        if self.path == "/api/config":
            return self._json(
                {
                    "prompts": agent.PROMPTS,
                    "model": bool(self.server.model),
                    "cutoff": agent.DEFAULT_CUTOFF,
                }
            )
        download = None
        if self.path in _WEB:
            name, mime = _WEB[self.path]
            asset = _ROOT / "web" / name
        else:
            parent, _, download = self.path.rpartition("/")
            if parent != "/examples" or download not in _EXAMPLES:
                return self.send_error(404)
            mime = _EXAMPLES[download]
            asset = _ROOT / "examples" / download
        try:
            body = asset.read_bytes()
        except OSError:
            return self.send_error(404)
        if mime != "application/pdf":
            mime += "; charset=utf-8"
        self._send(200, body, mime, download)

    do_HEAD = do_GET

    def do_POST(self):
        if not self._local():
            return
        if self.path not in ("/api/ask", "/api/report"):
            return self.send_error(404)
        if (
            len(self.headers.get_all("Content-Type", [])) != 1
            or self.headers.get_content_type() != "application/json"
            or self.headers.get_content_charset("utf-8") != "utf-8"
            or "Content-Encoding" in self.headers
        ):
            return self.send_error(415)
        lengths = self.headers.get_all("Content-Length", [])
        if "Transfer-Encoding" in self.headers or len(lengths) > 1:
            return self.send_error(400)
        if not lengths:
            return self.send_error(411)
        raw = lengths[0]
        if not (raw.isascii() and raw.isdecimal()):
            return self.send_error(400)
        if len(raw) > 8 or int(raw) > _MAX_BODY:
            return self._json({"error": "Request exceeds 10 MB."}, 413)
        body = self.rfile.read(int(raw))
        if len(body) != int(raw):
            return self.send_error(400)
        try:
            payload = agent.read_json(body.decode("utf-8"))
            if (
                not isinstance(payload, dict)
                or "question" not in payload
                or payload.keys() - _FIELDS
            ):
                raise ValueError(
                    "Expected a question and supported investigation fields."
                )
            for key, value in payload.items():
                if value is None and key in _OPTIONAL:
                    continue
                if not isinstance(value, str):
                    raise ValueError(f"{key} must be a string.")
                if len(value.encode("utf-8")) > agent.LIMIT:
                    return self._json({"error": "Each input is limited to 4 MB."}, 413)
            params = {k: v for k, v in payload.items() if v is not None}
            result = agent.investigate(**params, model=self.server.model)
        except UnicodeError:
            return self._json({"error": "Use valid UTF-8 text."}, 400)
        except ValueError as exc:
            return self._json({"error": str(exc)}, 400)
        except Exception:
            return self.send_error(500)
        try:
            if self.path == "/api/ask":
                return self._json(result)
            from .report import render

            html = render(result).encode("utf-8")
        except (ConnectionError, TimeoutError):
            return
        except Exception:
            return self.send_error(500)
        self._send(200, html, "text/html; charset=utf-8", "fieldwork.html")


def serve(port=8765, *, model=None, open_browser=False):
    """Run until interrupted. Only the operator can configure the optional local model."""
    with LocalServer(port, model=model) as server:
        url = server.origin + "/"
        print(f"Fieldwork Agent · {url} · Ctrl+C to stop", flush=True)
        if open_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
