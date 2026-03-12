# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 autoexecra contributors
# Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import json
import logging
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict

from flask import Flask, Response, jsonify, request

from autoexecra.agent import AutoExecRAAgent
from autoexecra.ai_client import AIClient
from autoexecra.board_info import collect_board_info
from autoexecra.config import apply_model_settings, apply_runtime_settings, build_model_settings_payload, build_runtime_settings_payload, load_config, save_raw_config
from autoexecra.sessions import SessionStore
from autoexecra.webui import render_model_config_html, render_runtime_settings_html, render_webchat_html

logger = logging.getLogger(__name__)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _truncate_text(value: str, limit: int = 300) -> str:
    if len(value) <= limit:
        return value
    return value[:limit] + "..."


class AutoExecRAGateway:
    def __init__(self, config: Dict[str, Any], model_level: int):
        self.config = config
        self.model_level = model_level
        self.session_store = SessionStore(config["app"]["data_dir"])
        self.agent = AutoExecRAAgent(config, model_level=model_level)
        self.started_at = time.time()
        self._lock = threading.RLock()
        self._tasks: Dict[str, Dict[str, Any]] = {}

    @property
    def auth_token(self) -> str:
        return str(self.config.get("gateway", {}).get("auth_token", "") or "")

    def health_payload(self) -> Dict[str, Any]:
        return {
            "ok": True,
            "uptime_seconds": round(time.time() - self.started_at, 3),
            "board": collect_board_info(),
        }

    def status_payload(self) -> Dict[str, Any]:
        return {
            "ok": True,
            "gateway": {
                "host": self.config.get("gateway", {}).get("host", "127.0.0.1"),
                "port": self.config.get("gateway", {}).get("port", 8080),
                "auth_enabled": bool(self.auth_token),
                "default_session": self.config.get("gateway", {}).get("session_id", "main"),
            },
            "app": {
                "name": self.config.get("app", {}).get("name", "autoexecra"),
                "workspace_root": self.config.get("app", {}).get("workspace_root", "."),
                "data_dir": self.config.get("app", {}).get("data_dir", ".autoexecra-data"),
            },
            "models": build_model_settings_payload(self.config, default_level=self.model_level, include_secrets=False),
            "sessions": self.session_store.list_sessions(),
        }

    def model_settings_payload(self) -> Dict[str, Any]:
        return build_model_settings_payload(self.config, default_level=self.model_level)

    def runtime_settings_payload(self) -> Dict[str, Any]:
        return build_runtime_settings_payload(self.config)

    def save_model_settings(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        config_path = self.config.get("_meta", {}).get("config_path")
        if not config_path:
            raise RuntimeError("Current gateway config is not backed by a writable config file.")

        with self._lock:
            raw_config = json.loads(Path(config_path).read_text(encoding="utf-8"))
            updated_raw = apply_model_settings(raw_config, payload, default_level=self.model_level)
            save_raw_config(config_path, updated_raw)
            self.config = load_config(config_path)
            self.agent = AutoExecRAAgent(self.config, model_level=self.model_level)
            return self.model_settings_payload()

    def save_runtime_settings(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        config_path = self.config.get("_meta", {}).get("config_path")
        if not config_path:
            raise RuntimeError("Current gateway config is not backed by a writable config file.")

        with self._lock:
            raw_config = json.loads(Path(config_path).read_text(encoding="utf-8"))
            updated_raw = apply_runtime_settings(raw_config, payload)
            save_raw_config(config_path, updated_raw)
            self.config = load_config(config_path)
            self.agent = AutoExecRAAgent(self.config, model_level=self.model_level)
            return self.runtime_settings_payload()

    def probe_model(self, level: int) -> Dict[str, Any]:
        model_config = self.config.get("ai", {}).get(f"level{level}", {})
        if not model_config:
            return {
                "success": False,
                "response_received": False,
                "error": f"Model level{level} does not exist.",
                "level": level,
            }

        client = AIClient(self.config, model_level=level)
        if hasattr(client, "model_config") and isinstance(client.model_config, dict):
            client.model_config["enable_thinking"] = False
        result = client.call_simple(
            system_prompt=(
                "You are performing an API connectivity self-check. "
                "Reply with exactly AUTOEXECRA_OK. Do not explain. Do not add markdown."
            ),
            user_prompt="Return exactly AUTOEXECRA_OK.",
            temperature=0,
            max_tokens=32,
            stream=False,
            append_board_info=False,
        )
        content = (result.get("content") or "").strip()
        exact_match = content == "AUTOEXECRA_OK"
        return {
            **result,
            "level": level,
            "name": model_config.get("name", f"Model {level}"),
            "response_received": bool(result.get("success")),
            "exact_match": exact_match,
            "success": bool(result.get("success")),
        }

    def ensure_session(self, session_id: str) -> Dict[str, Any]:
        session = self.session_store.load_session(session_id)
        if not session.get("messages"):
            self.session_store.save_session(session)
        return session

    def create_session(self, session_id: str | None = None, name: str | None = None) -> Dict[str, Any]:
        with self._lock:
            return self.session_store.create_session(session_id=session_id, name=name)

    def update_session_metadata(self, session_id: str, name: str | None = None) -> Dict[str, Any]:
        with self._lock:
            return self.session_store.update_session_metadata(session_id=session_id, name=name)

    def chat_history(self, session_id: str) -> Dict[str, Any]:
        return self.ensure_session(session_id)

    def inject(self, session_id: str, content: str, role: str = "assistant") -> Dict[str, Any]:
        return self.session_store.inject_message(session_id, content=content, role=role)

    def export_session(self, session_id: str) -> Dict[str, Any]:
        return self.session_store.export_session(session_id)

    def import_session(
        self,
        bundle: Dict[str, Any],
        *,
        overwrite: bool = False,
        session_id: str | None = None,
        name: str | None = None,
    ) -> Dict[str, Any]:
        with self._lock:
            return self.session_store.import_session(
                bundle,
                overwrite=overwrite,
                session_id=session_id,
                name=name,
            )

    def run_agent(self, session_id: str, message: str, event_callback: Any = None) -> Dict[str, Any]:
        with self._lock:
            history = self.session_store.transcript(session_id)
            self.session_store.append_message(session_id, role="user", content=message)
            result = self.agent.run(message, history=history, event_callback=event_callback)
            if result.get("success"):
                self.session_store.append_message(
                    session_id,
                    role="assistant",
                    content=result.get("content", ""),
                    meta={
                        "finish_reason": result.get("finish_reason", "stop"),
                        "usage": result.get("usage", {}),
                    },
                )
            else:
                self.session_store.append_message(
                    session_id,
                    role="assistant",
                    content=f"ERROR: {result.get('error', 'unknown error')}",
                    meta={"error": True},
                )
            return result

    def _record_task_event(self, task_id: str, event: Dict[str, Any]) -> None:
        with self._lock:
            task = self._tasks.get(task_id)
            if not task:
                return
            task["events"].append(
                {
                    "id": uuid.uuid4().hex,
                    "timestamp": _utc_now(),
                    **event,
                }
            )
            task["events"] = task["events"][-80:]
            task["updated_at"] = _utc_now()

    def _set_task_state(self, task_id: str, state: str, result: Dict[str, Any] | None = None) -> None:
        with self._lock:
            task = self._tasks.get(task_id)
            if not task:
                return
            task["state"] = state
            task["updated_at"] = _utc_now()
            if result is not None:
                task["result"] = result

    def start_agent_task(self, session_id: str, message: str) -> Dict[str, Any]:
        with self._lock:
            running_task = next(
                (
                    task
                    for task in self._tasks.values()
                    if task.get("session_id") == session_id and task.get("state") == "running"
                ),
                None,
            )
            if running_task is not None:
                raise RuntimeError("当前会话仍在处理中，请等待完成后再发送新消息。")

            task_id = uuid.uuid4().hex
            task = {
                "id": task_id,
                "session_id": session_id,
                "state": "running",
                "created_at": _utc_now(),
                "updated_at": _utc_now(),
                "events": [],
                "result": None,
            }
            self._tasks[task_id] = task

        def _worker() -> None:
            def _callback(event: Dict[str, Any]) -> None:
                self._record_task_event(task_id, event)

            try:
                result = self.run_agent(session_id=session_id, message=message, event_callback=_callback)
                if result.get("success"):
                    self._set_task_state(
                        task_id,
                        "completed",
                        {
                            "success": True,
                            "content": result.get("content", ""),
                            "finish_reason": result.get("finish_reason", "stop"),
                            "model_name": result.get("model_name", ""),
                        },
                    )
                else:
                    self._set_task_state(
                        task_id,
                        "failed",
                        {
                            "success": False,
                            "error": result.get("error", "unknown error"),
                            "content": result.get("content", ""),
                        },
                    )
            except Exception as exc:
                logger.exception("Background agent task failed")
                self._record_task_event(task_id, {"type": "error", "message": f"执行失败：{exc}"})
                self._set_task_state(
                    task_id,
                    "failed",
                    {"success": False, "error": str(exc), "content": ""},
                )

        thread = threading.Thread(target=_worker, name=f"agent-task-{task_id[:8]}", daemon=True)
        thread.start()
        return self.get_agent_task(task_id)

    def get_agent_task(self, task_id: str) -> Dict[str, Any]:
        with self._lock:
            task = self._tasks.get(task_id)
            if task is None:
                raise KeyError(task_id)
            return json.loads(json.dumps(task, ensure_ascii=False))

    def handle_webhook(self, session_id: str, content: str, auto_reply: bool = True) -> Dict[str, Any]:
        self.session_store.append_message(session_id, role="user", content=content, meta={"source": "webhook"})
        if not auto_reply:
            return {"ok": True, "queued": True, "session_id": session_id}
        history = self.session_store.transcript(session_id)
        result = self.agent.run(content, history=history[:-1])
        if result.get("success"):
            self.session_store.append_message(session_id, role="assistant", content=result.get("content", ""), meta={"source": "webhook"})
        return result


def create_flask_app(app: AutoExecRAGateway) -> Flask:
    flask_app = Flask(__name__)

    @flask_app.before_request
    def _check_auth() -> Response | None:
        if not request.path.startswith("/api/"):
            return None
        token = app.auth_token
        if not token:
            return None
        if request.headers.get("Authorization", "") == f"Bearer {token}":
            return None
        return jsonify({"ok": False, "error": "Unauthorized"}), 401

    @flask_app.errorhandler(Exception)
    def _handle_error(exc: Exception):
        logger.exception("Gateway request failed")
        return jsonify({"ok": False, "error": str(exc)}), 500

    @flask_app.get("/")
    def index() -> Response:
        return Response(
            render_webchat_html(app.config.get("gateway", {}).get("web_title", "Autoexecra Embedded Gateway")),
            mimetype="text/html",
        )

    @flask_app.get("/models")
    def model_page() -> Response:
        return Response(
            render_model_config_html(app.config.get("gateway", {}).get("web_title", "Autoexecra Embedded Gateway")),
            mimetype="text/html",
        )

    @flask_app.get("/settings")
    def settings_page() -> Response:
        return Response(
            render_runtime_settings_html(app.config.get("gateway", {}).get("web_title", "Autoexecra Embedded Gateway")),
            mimetype="text/html",
        )

    @flask_app.get("/healthz")
    def healthz():
        return jsonify(app.health_payload())

    @flask_app.get("/api/status")
    def status():
        return jsonify(app.status_payload())

    @flask_app.get("/api/sessions")
    def sessions():
        return jsonify({"ok": True, "sessions": app.session_store.list_sessions()})

    @flask_app.post("/api/sessions")
    def create_session():
        payload = request.get_json(silent=True) or {}
        session = app.create_session(payload.get("session_id"), payload.get("name"))
        return jsonify({"ok": True, "session": session})

    @flask_app.patch("/api/sessions/<session_id>")
    def update_session(session_id: str):
        payload = request.get_json(silent=True) or {}
        session = app.update_session_metadata(session_id, name=payload.get("name"))
        return jsonify({"ok": True, "session": session})

    @flask_app.delete("/api/sessions/<session_id>")
    def delete_session(session_id: str):
        if session_id == "main":
            return jsonify({"ok": False, "error": "Cannot delete main session"}), 400
        success = app.session_store.delete_session(session_id)
        return jsonify({"ok": success})

    @flask_app.get("/api/sessions/<session_id>")
    def session_detail(session_id: str):
        return jsonify(app.chat_history(session_id))

    @flask_app.get("/api/sessions/<session_id>/export")
    def export_session(session_id: str):
        payload = app.export_session(session_id)
        return Response(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            mimetype="application/json",
            headers={
                "Content-Disposition": f'attachment; filename="{session_id}.autoexecra-session.json"',
            },
        )

    @flask_app.post("/api/sessions/import")
    def import_session():
        payload = request.get_json(silent=True) or {}
        session = app.import_session(
            payload.get("bundle") or payload,
            overwrite=bool(payload.get("overwrite", False)),
            session_id=payload.get("session_id"),
            name=payload.get("name"),
        )
        return jsonify({"ok": True, "session": session})

    @flask_app.get("/api/models")
    def models():
        return jsonify({"ok": True, **app.model_settings_payload()})

    @flask_app.post("/api/models")
    def save_models():
        payload = request.get_json(silent=True) or {}
        result = app.save_model_settings(payload)
        return jsonify({"ok": True, **result})

    @flask_app.get("/api/settings")
    def get_settings():
        return jsonify({"ok": True, **app.runtime_settings_payload()})

    @flask_app.post("/api/settings")
    def save_settings():
        payload = request.get_json(silent=True) or {}
        result = app.save_runtime_settings(payload)
        return jsonify({"ok": True, **result})

    @flask_app.post("/api/models/test")
    def test_model():
        payload = request.get_json(silent=True) or {}
        level = int(payload.get("level") or 0)
        result = app.probe_model(level)
        return jsonify({"ok": result.get("success", False), "result": result})

    @flask_app.post("/api/agent")
    def agent_call():
        payload = request.get_json(silent=True) or {}
        session_id = payload.get("session_id") or app.config.get("gateway", {}).get("session_id", "main")
        message = payload.get("message", "")
        result = app.run_agent(session_id=session_id, message=message)
        return jsonify({"ok": result.get("success", False), "session_id": session_id, "result": result}), (200 if result.get("success") else 500)

    @flask_app.post("/api/agent/tasks")
    def create_agent_task():
        payload = request.get_json(silent=True) or {}
        session_id = payload.get("session_id") or app.config.get("gateway", {}).get("session_id", "main")
        message = str(payload.get("message") or "").strip()
        if not message:
            return jsonify({"ok": False, "error": "message is required"}), 400
        task = app.start_agent_task(session_id=session_id, message=message)
        return jsonify({"ok": True, "task": task})

    @flask_app.get("/api/agent/tasks/<task_id>")
    def get_agent_task(task_id: str):
        try:
            task = app.get_agent_task(task_id)
        except KeyError:
            return jsonify({"ok": False, "error": "Task not found"}), 404
        if task.get("result") and task["result"].get("content"):
            task["result"]["content"] = _truncate_text(str(task["result"].get("content") or ""), 4000)
        return jsonify({"ok": True, "task": task})

    @flask_app.post("/api/send")
    def send_only():
        payload = request.get_json(silent=True) or {}
        session_id = payload.get("session_id") or app.config.get("gateway", {}).get("session_id", "main")
        app.session_store.append_message(session_id, role="user", content=payload.get("message", ""), meta={"source": "send"})
        return jsonify({"ok": True, "session_id": session_id})

    @flask_app.post("/api/chat.inject")
    def inject():
        payload = request.get_json(silent=True) or {}
        session_id = payload.get("session_id") or app.config.get("gateway", {}).get("session_id", "main")
        session = app.inject(session_id=session_id, content=payload.get("content", ""), role=payload.get("role", "assistant"))
        return jsonify({"ok": True, "session": session})

    @flask_app.post("/api/webhook/<session_id>")
    def webhook(session_id: str):
        payload = request.get_json(silent=True) or {}
        auto_reply = bool(payload.get("auto_reply", True))
        text = payload.get("message") or payload.get("content") or ""
        result = app.handle_webhook(session_id=session_id, content=text, auto_reply=auto_reply)
        return jsonify({"ok": result.get("success", True), "result": result}), (200 if result.get("success", True) else 500)

    return flask_app


def run_gateway(config: Dict[str, Any], model_level: int, host: str | None = None, port: int | None = None) -> None:
    gateway_config = config.get("gateway", {})
    bind_host = host or gateway_config.get("host", "127.0.0.1")
    bind_port = int(port or gateway_config.get("port", 8080))
    app = AutoExecRAGateway(config, model_level=model_level)
    app.ensure_session(gateway_config.get("session_id", "main"))
    flask_app = create_flask_app(app)
    logger.info("autoexecra gateway listening on http://%s:%s", bind_host, bind_port)
    flask_app.run(host=bind_host, port=bind_port, threaded=True)
