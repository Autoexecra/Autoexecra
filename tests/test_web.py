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
    (static_dir / "cases.html").write_text("<html><body>cases</body></html>", encoding="utf-8")
    (static_dir / "runs.html").write_text("<html><body>runs</body></html>", encoding="utf-8")
    (static_dir / "reports.html").write_text("<html><body>reports</body></html>", encoding="utf-8")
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

        with urlopen(f"{base}/cases") as response:
            assert "cases" in response.read().decode("utf-8")

        with urlopen(f"{base}/runs") as response:
            assert "runs" in response.read().decode("utf-8")

        with urlopen(f"{base}/reports") as response:
            assert "reports" in response.read().decode("utf-8")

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
    cases_html = (project_root / "webui_static" / "cases.html").read_text(encoding="utf-8")
    runs_html = (project_root / "webui_static" / "runs.html").read_text(encoding="utf-8")
    reports_html = (project_root / "webui_static" / "reports.html").read_text(encoding="utf-8")
    chat_html = (project_root / "webui_static" / "chat.html").read_text(encoding="utf-8")

    assert shared_js.count("{id: '") >= 20
    assert "maple-study" in shared_js
    assert "retro-arcade" in shared_js
    assert "sakura-blush" in shared_js

    assert "嵌入式测试工作台" in index_html
    assert 'id="appTabs"' in index_html
    assert 'href="/cases"' in index_html
    assert 'href="/runs"' in index_html
    assert 'href="/reports"' in index_html
    assert 'href="/chat"' in index_html

    assert "测试 Case 库" in cases_html
    assert 'id="caseLauncher"' in cases_html
    assert 'id="caseSearch"' in cases_html
    assert 'id="caseActionOutput"' in cases_html
    assert 'id="newCaseId"' in cases_html
    assert 'id="caseTerminalLog"' in cases_html

    assert "执行中心" in runs_html
    assert 'id="testStepsPath"' in runs_html
    assert 'id="actionOutput"' in runs_html
    assert 'id="exampleQuickFill"' in runs_html
    assert 'id="terminalCommand"' in runs_html
    assert 'id="terminalOutput"' in runs_html

    assert "报告查看" in reports_html
    assert 'id="reportList"' in reports_html
    assert 'id="reportViewer"' in reports_html
    assert 'id="manualSkillName"' in reports_html
    assert 'id="manualCasePicker"' in reports_html

    assert "Agent 会话窗口" in chat_html
    assert 'id="chatMessages"' in chat_html
    assert 'id="sessionList"' in chat_html