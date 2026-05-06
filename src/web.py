from __future__ import annotations

import json
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse
from typing import Callable


MIME_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
}


def build_handler(run_callback: Callable[[dict], dict], static_dir: Path | None = None) -> type[BaseHTTPRequestHandler]:
    static_root = (static_dir or (Path(__file__).resolve().parent.parent / "webui_static")).resolve()

    class Handler(BaseHTTPRequestHandler):
        def _send_json(self, payload: dict, code: int = 200) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _send_bytes(self, payload: bytes, content_type: str, code: int = 200) -> None:
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def _serve_static(self, request_path: str) -> None:
            relative = request_path.strip() or "/"
            if relative in {"/", ""}:
                candidate = static_root / "index.html"
            elif relative == "/cases":
                candidate = static_root / "cases.html"
            elif relative == "/runs":
                candidate = static_root / "runs.html"
            elif relative == "/reports":
                candidate = static_root / "reports.html"
            elif relative == "/chat":
                candidate = static_root / "chat.html"
            elif relative == "/models":
                candidate = static_root / "models.html"
            elif relative == "/settings":
                candidate = static_root / "settings.html"
            else:
                candidate = (static_root / relative.lstrip("/")).resolve()
                if static_root not in candidate.parents and candidate != static_root:
                    self._send_json({"error": "not found"}, code=404)
                    return
            if not candidate.exists() or not candidate.is_file():
                self._send_json({"error": "not found"}, code=404)
                return
            content_type = MIME_TYPES.get(candidate.suffix.lower(), "application/octet-stream")
            self._send_bytes(candidate.read_bytes(), content_type)

        def _handle_api_get(self, request_path: str) -> None:
            if request_path == "/api/overview":
                self._send_json(run_callback({"action": "overview"}))
                return
            if request_path == "/api/status":
                self._send_json(run_callback({"action": "overview"}))
                return
            if request_path == "/api/manual-results":
                self._send_json(run_callback({"action": "manual-results"}))
                return
            self._send_json({"error": "not found"}, code=404)

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            if parsed.path == "/health":
                self._send_json({"ok": True})
                return
            if parsed.path.startswith("/api/"):
                self._handle_api_get(parsed.path)
                return
            self._serve_static(parsed.path)

        def do_POST(self) -> None:
            if self.path != "/api/run":
                self._send_json({"error": "not found"}, code=404)
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                body = self.rfile.read(length).decode("utf-8") if length > 0 else "{}"
                payload = json.loads(body)
                response = run_callback(payload)
                self._send_json(response)
            except Exception as exc:
                self._send_json({"error": str(exc)}, code=500)

    return Handler


def run_web_server(host: str, port: int, run_callback: Callable[[dict], dict]) -> None:
    server = ThreadingHTTPServer((host, port), build_handler(run_callback))
    print(f"Web server listening on http://{host}:{port}")
    server.serve_forever()
