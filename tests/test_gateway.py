# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 autoexecra contributors
# Licensed under the Apache License, Version 2.0.

import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from autoexecra.config import load_config
from autoexecra.gateway import AutoExecRAGateway, create_flask_app


class FakeAIClient:
    def call(self, messages, tools=None, temperature=None, max_tokens=None, stream=False):
        return {
            "success": True,
            "content": "gateway response",
            "tool_calls": [],
            "finish_reason": "stop",
            "usage": {"total_tokens": 1},
            "assistant_message": {"role": "assistant", "content": "gateway response", "tool_calls": []},
        }

    def call_simple(self, system_prompt, user_prompt, **kwargs):
        return {"success": True, "content": "AUTOEXECRA_OK"}


class GatewayTests(unittest.TestCase):
    def _make_config(self, temp_dir: str, auth_token: str = ""):
        return {
            "app": {
                "name": "autoexecra",
                "workspace_root": temp_dir,
                "data_dir": temp_dir,
                "default_model_level": 1,
                "max_tool_rounds": 3,
                "command_timeout_seconds": 5,
                "max_output_chars": 4000,
                "append_board_info": False,
            },
            "gateway": {
                "host": "127.0.0.1",
                "port": 0,
                "auth_token": auth_token,
                "session_id": "main",
                "web_title": "Test Gateway",
            },
            "ai": {
                "level1": {
                    "api_key": "x",
                    "model": "demo",
                    "base_url": "https://example.com/v1",
                    "temperature": 0.1,
                    "max_tokens": 1024,
                }
            },
        }

    def _request(self, method: str, url: str, payload=None, token: str = ""):
        raise NotImplementedError

    def test_gateway_http_endpoints(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            app = AutoExecRAGateway(self._make_config(temp_dir), model_level=1)
            app.agent.ai_client = FakeAIClient()
            flask_app = create_flask_app(app)
            client = flask_app.test_client()

            index = client.get("/")
            self.assertEqual(index.status_code, 200)
            self.assertIn("Test Gateway", index.get_data(as_text=True))
            self.assertIn("打开模型配置页", index.get_data(as_text=True))
            self.assertIn("主题风格", index.get_data(as_text=True))
            self.assertIn("Win7 半透明玻璃", index.get_data(as_text=True))
            self.assertIn("沙漠幻昼", index.get_data(as_text=True))
            self.assertIn("打开系统配置页", index.get_data(as_text=True))

            models_page = client.get("/models")
            self.assertEqual(models_page.status_code, 200)
            self.assertIn("模型配置中心", models_page.get_data(as_text=True))
            self.assertIn("主题风格", models_page.get_data(as_text=True))
            self.assertIn("赛博网格", models_page.get_data(as_text=True))

            settings_page = client.get("/settings")
            self.assertEqual(settings_page.status_code, 200)
            self.assertIn("系统配置中心", settings_page.get_data(as_text=True))
            self.assertIn("web_title` 使用内置默认值", settings_page.get_data(as_text=True))

            health = client.get("/healthz")
            self.assertEqual(health.status_code, 200)
            self.assertTrue(health.get_json()["ok"])

            sessions = client.get("/api/sessions")
            self.assertEqual(sessions.status_code, 200)
            self.assertIn("sessions", sessions.get_json())

            created = client.post("/api/sessions", json={})
            self.assertEqual(created.status_code, 200)
            self.assertTrue(created.get_json()["session"]["id"].startswith("session-"))

            result = client.post("/api/agent", json={"session_id": "lab", "message": "ping"})
            self.assertEqual(result.status_code, 200)
            self.assertTrue(result.get_json()["ok"])

            session = client.get("/api/sessions/lab")
            self.assertEqual(session.status_code, 200)
            self.assertEqual(len(session.get_json()["messages"]), 2)

            task_start = client.post("/api/agent/tasks", json={"session_id": "live", "message": "ping"})
            self.assertEqual(task_start.status_code, 200)
            task_id = task_start.get_json()["task"]["id"]
            final_task = None
            for _ in range(20):
                polled = client.get(f"/api/agent/tasks/{task_id}")
                self.assertEqual(polled.status_code, 200)
                final_task = polled.get_json()["task"]
                if final_task["state"] != "running":
                    break
                time.sleep(0.05)
            self.assertIsNotNone(final_task)
            self.assertEqual(final_task["state"], "completed")
            self.assertTrue(final_task["events"])
            self.assertEqual(final_task["result"]["content"], "gateway response")

    def test_gateway_auth_token(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            app = AutoExecRAGateway(self._make_config(temp_dir, auth_token="secret"), model_level=1)
            flask_app = create_flask_app(app)
            client = flask_app.test_client()

            unauthorized = client.get("/api/status")
            self.assertEqual(unauthorized.status_code, 401)

            authorized = client.get("/api/status", headers={"Authorization": "Bearer secret"})
            self.assertEqual(authorized.status_code, 200)
            self.assertTrue(authorized.get_json()["ok"])

    def test_gateway_model_config_endpoints(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "config.json"
            config_path.write_text(
                json.dumps(
                    {
                        "app": {
                            "name": "autoexecra",
                            "workspace_root": ".",
                            "data_dir": temp_dir,
                            "default_model_level": 1,
                            "max_tool_rounds": 3,
                            "command_timeout_seconds": 5,
                            "max_output_chars": 4000,
                            "append_board_info": False,
                        },
                        "gateway": {
                            "host": "127.0.0.1",
                            "port": 0,
                            "auth_token": "",
                            "session_id": "main",
                            "web_title": "Test Gateway",
                        },
                        "ai": {
                            "level1": {
                                "name": "primary",
                                "api_key": "x",
                                "model": "demo",
                                "base_url": "https://example.com/v1",
                                "temperature": 0.1,
                                "max_tokens": 1024,
                            }
                        },
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )

            app = AutoExecRAGateway(load_config(config_path), model_level=1)
            flask_app = create_flask_app(app)
            client = flask_app.test_client()

            models = client.get("/api/models")
            self.assertEqual(models.status_code, 200)
            self.assertEqual(models.get_json()["routing"]["selected_level"], 1)

            save_result = client.post(
                "/api/models",
                json={
                    "routing": {"mode": "auto", "selected_level": 2, "auto_levels": [2, 1]},
                    "models": [
                        {
                            "level": 1,
                            "name": "primary",
                            "provider": "demo",
                            "model": "demo-1",
                            "base_url": "https://example.com/v1",
                            "api_key": "x",
                            "temperature": 0.1,
                            "max_tokens": 1024,
                            "enable_thinking": False,
                            "included_in_auto": True,
                        },
                        {
                            "level": 2,
                            "name": "backup",
                            "provider": "demo",
                            "model": "demo-2",
                            "base_url": "https://example.com/v1",
                            "api_key": "y",
                            "temperature": 0.2,
                            "max_tokens": 2048,
                            "enable_thinking": True,
                            "included_in_auto": True,
                        },
                    ],
                },
            )
            self.assertEqual(save_result.status_code, 200)
            self.assertEqual(save_result.get_json()["routing"]["mode"], "auto")
            self.assertEqual(save_result.get_json()["routing"]["auto_levels"], [2, 1])

            with patch("autoexecra.gateway.AIClient", return_value=FakeAIClient()):
                probe_result = client.post("/api/models/test", json={"level": 1})
                self.assertEqual(probe_result.status_code, 200)
                self.assertTrue(probe_result.get_json()["ok"])
                self.assertTrue(probe_result.get_json()["result"]["response_received"])

            reloaded = json.loads(config_path.read_text(encoding="utf-8"))
            self.assertEqual(reloaded["ai"]["routing"]["mode"], "auto")
            self.assertEqual(reloaded["ai"]["level2"]["name"], "backup")

    def test_gateway_runtime_settings_endpoints(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "config.json"
            config_path.write_text(
                json.dumps(
                    {
                        "app": {
                            "name": "autoexecra",
                            "workspace_root": ".",
                            "data_dir": temp_dir,
                            "default_model_level": 1,
                            "max_tool_rounds": 3,
                            "command_timeout_seconds": 5,
                            "max_output_chars": 4000,
                            "append_board_info": False,
                        },
                        "gateway": {
                            "host": "127.0.0.1",
                            "port": 8080,
                            "auth_token": "",
                            "session_id": "main",
                            "web_title": "Should be ignored",
                        },
                        "log": {
                            "debug_mode": {
                                "enabled": False,
                                "show_llm_prompts": True,
                                "show_llm_responses": True,
                            }
                        },
                        "ai": {
                            "level1": {
                                "name": "primary",
                                "api_key": "x",
                                "model": "demo",
                                "base_url": "https://example.com/v1",
                                "temperature": 0.1,
                                "max_tokens": 1024,
                            }
                        },
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )

            app = AutoExecRAGateway(load_config(config_path), model_level=1)
            client = create_flask_app(app).test_client()

            current = client.get("/api/settings")
            self.assertEqual(current.status_code, 200)
            self.assertEqual(current.get_json()["app"]["max_tool_rounds"], 3)
            self.assertEqual(current.get_json()["gateway"]["web_title"], "Autoexecra Embedded Gateway")

            saved = client.post(
                "/api/settings",
                json={
                    "app": {
                        "name": "ops-console",
                        "default_model_level": 1,
                        "max_tool_rounds": 11,
                        "command_timeout_seconds": 33,
                        "max_output_chars": 8888,
                        "append_board_info": True,
                    },
                    "gateway": {
                        "host": "0.0.0.0",
                        "port": 19090,
                        "auth_token": "token-1",
                        "session_id": "ops-main",
                    },
                    "log": {
                        "debug_mode": {
                            "enabled": True,
                            "show_llm_prompts": False,
                            "show_llm_responses": True,
                        }
                    },
                },
            )
            self.assertEqual(saved.status_code, 200)
            self.assertEqual(saved.get_json()["app"]["max_tool_rounds"], 11)
            self.assertEqual(saved.get_json()["gateway"]["port"], 19090)

            reloaded = json.loads(config_path.read_text(encoding="utf-8"))
            self.assertEqual(reloaded["app"]["max_tool_rounds"], 11)
            self.assertEqual(reloaded["gateway"]["session_id"], "ops-main")
            self.assertNotIn("web_title", reloaded["gateway"])
            self.assertTrue(reloaded["log"]["debug_mode"]["enabled"])
    def test_gateway_session_name_and_rename(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            config = self._make_config(temp_dir, auth_token="")
            gateway = AutoExecRAGateway(config, model_level=1)
            client = create_flask_app(gateway).test_client()

            # Create session with custom name
            create_result = client.post("/api/sessions", json={"name": "测试会话"})
            self.assertEqual(create_result.status_code, 200)
            created_session = create_result.get_json()["session"]
            self.assertEqual(created_session["name"], "测试会话")
            session_id = created_session["id"]

            # Verify name appears in session list
            list_result = client.get("/api/sessions")
            sessions = list_result.get_json()["sessions"]
            matching = [s for s in sessions if s["id"] == session_id]
            self.assertEqual(len(matching), 1)
            self.assertEqual(matching[0]["name"], "测试会话")

            # Rename the session
            rename_result = client.patch(f"/api/sessions/{session_id}", json={"name": "重命名会话"})
            self.assertEqual(rename_result.status_code, 200)
            renamed_session = rename_result.get_json()["session"]
            self.assertEqual(renamed_session["name"], "重命名会话")

            # Verify rename persists
            detail_result = client.get(f"/api/sessions/{session_id}")
            self.assertEqual(detail_result.get_json()["name"], "重命名会话")

            # Create session without name (should auto-generate)
            auto_result = client.post("/api/sessions", json={})
            auto_session = auto_result.get_json()["session"]
            self.assertIn("session-", auto_session["id"])
            self.assertEqual(auto_session["name"], auto_session["id"])

    def test_gateway_session_export_and_import(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            config = self._make_config(temp_dir, auth_token="")
            gateway = AutoExecRAGateway(config, model_level=1)
            gateway.agent.ai_client = FakeAIClient()
            client = create_flask_app(gateway).test_client()

            client.post("/api/agent", json={"session_id": "portable", "message": "ping"})

            exported = client.get("/api/sessions/portable/export")
            self.assertEqual(exported.status_code, 200)
            bundle = json.loads(exported.get_data(as_text=True))
            self.assertEqual(bundle["session"]["id"], "portable")

            imported = client.post("/api/sessions/import", json={"bundle": bundle})
            self.assertEqual(imported.status_code, 200)
            imported_session = imported.get_json()["session"]
            self.assertTrue(imported_session["id"].startswith("portable"))
            self.assertEqual(len(imported_session["messages"]), 2)
            self.assertIn("memory", imported_session)


if __name__ == "__main__":
    unittest.main()