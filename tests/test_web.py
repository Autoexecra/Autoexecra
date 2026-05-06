import json
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.request import Request, urlopen

from src.web import build_handler


def test_web_server_serves_static_and_api(tmp_path: Path) -> None:
    static_dir = tmp_path / "webui_static"
    static_dir.mkdir()
    (static_dir / "index.html").write_text("<html><body>index</body></html>", encoding="utf-8")
    (static_dir / "chat.html").write_text("<html><body>chat</body></html>", encoding="utf-8")
    (static_dir / "models.html").write_text("<html><body>models</body></html>", encoding="utf-8")
    (static_dir / "settings.html").write_text("<html><body>settings</body></html>", encoding="utf-8")
    (static_dir / "base.css").write_text("body{}", encoding="utf-8")

    def callback(payload: dict) -> dict:
        if payload.get("action") == "overview":
            return {"ok": True, "source": "overview"}
        if payload.get("action") == "agent-chat":
            return {"message": "chat-ok", "model": "mock"}
        return {"echo": payload.get("action", "")}

    server = ThreadingHTTPServer(("127.0.0.1", 0), build_handler(callback, static_dir=static_dir))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        with urlopen(f"{base}/") as response:
            assert "index" in response.read().decode("utf-8")

        with urlopen(f"{base}/api/overview") as response:
            payload = json.loads(response.read().decode("utf-8"))
            assert payload["source"] == "overview"

        with urlopen(f"{base}/chat") as response:
            assert "chat" in response.read().decode("utf-8")

        request = Request(
            f"{base}/api/run",
            data=json.dumps({"action": "ping"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(request) as response:
            payload = json.loads(response.read().decode("utf-8"))
            assert payload["echo"] == "ping"

        chat_request = Request(
            f"{base}/api/run",
            data=json.dumps({"action": "agent-chat", "message": "hello", "history": []}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(chat_request) as response:
            payload = json.loads(response.read().decode("utf-8"))
            assert payload["message"] == "chat-ok"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_web_assets_include_full_theme_set_and_chat_launcher() -> None:
    project_root = Path(__file__).resolve().parents[1]
    shared_js = (project_root / "webui_static" / "shared.js").read_text(encoding="utf-8")
    index_html = (project_root / "webui_static" / "index.html").read_text(encoding="utf-8")
    chat_html = (project_root / "webui_static" / "chat.html").read_text(encoding="utf-8")

    assert shared_js.count("{id: '") >= 20
    assert "maple-study" in shared_js
    assert "retro-arcade" in shared_js
    assert "sakura-blush" in shared_js

    assert "Case 启动器" in index_html
    assert 'id="caseLauncher"' in index_html
    assert 'href="/chat"' in index_html

    assert "Agent 会话窗口" in chat_html
    assert 'id="chatMessages"' in chat_html