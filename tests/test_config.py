# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 autoexecra contributors
# Licensed under the Apache License, Version 2.0.

import os
import tempfile
import unittest
from pathlib import Path

from autoexecra.config import apply_model_settings, apply_runtime_settings, build_runtime_settings_payload, get_ai_routing, load_config, validate_config


class ConfigTests(unittest.TestCase):
    def test_load_config_resolves_api_key_env(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "config.json"
            config_path.write_text(
                """
                {
                  "app": {"workspace_root": "."},
                  "ai": {
                    "level1": {
                      "model": "demo",
                      "base_url": "https://example.com/v1",
                      "api_key_env": "TEST_AUTOEXECRA_KEY",
                      "temperature": 0.1,
                      "max_tokens": 1024
                    }
                  }
                }
                """,
                encoding="utf-8",
            )
            os.environ["TEST_AUTOEXECRA_KEY"] = "secret"
            config = load_config(config_path)
            self.assertEqual(config["ai"]["level1"]["api_key"], "secret")
            validate_config(config, 1)

    def test_load_config_accepts_direct_key_in_api_key_env_for_compatibility(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "config.json"
            config_path.write_text(
                """
                {
                  "app": {"workspace_root": "."},
                  "ai": {
                    "level1": {
                      "model": "demo",
                      "base_url": "https://example.com/v1",
                      "api_key_env": "sk-compat-key",
                      "temperature": 0.1,
                      "max_tokens": 1024
                    }
                  }
                }
                """,
                encoding="utf-8",
            )

            config = load_config(config_path)

            self.assertEqual(config["ai"]["level1"]["api_key"], "sk-compat-key")
            validate_config(config, 1)

    def test_get_ai_routing_defaults_to_available_models(self) -> None:
        config = {
            "app": {"default_model_level": 2},
            "ai": {
                "level1": {"model": "a"},
                "level2": {"model": "b"},
            },
        }

        routing = get_ai_routing(config)

        self.assertEqual(routing["mode"], "manual")
        self.assertEqual(routing["selected_level"], 2)
        self.assertEqual(routing["auto_levels"], [1, 2])

    def test_apply_model_settings_rewrites_levels_and_routing(self) -> None:
        raw_config = {
            "app": {"workspace_root": "."},
            "ai": {
                "level1": {"name": "old", "model": "a"},
            },
        }

        updated = apply_model_settings(
            raw_config,
            {
                "routing": {"mode": "auto", "selected_level": 2, "auto_levels": [2, 1]},
                "models": [
                    {"level": 2, "name": "fallback", "provider": "demo", "model": "m2", "base_url": "https://example.com/v1", "api_key": "k2", "temperature": 0.2, "max_tokens": 2048, "enable_thinking": True},
                    {"level": 1, "name": "primary", "provider": "demo", "model": "m1", "base_url": "https://example.com/v1", "api_key": "k1", "temperature": 0.1, "max_tokens": 1024},
                ],
            },
            default_level=1,
        )

        self.assertEqual(updated["ai"]["routing"]["mode"], "auto")
        self.assertEqual(updated["ai"]["routing"]["selected_level"], 2)
        self.assertEqual(updated["ai"]["routing"]["auto_levels"], [2, 1])
        self.assertEqual(updated["ai"]["level1"]["name"], "primary")
        self.assertEqual(updated["ai"]["level2"]["name"], "fallback")

    def test_runtime_settings_payload_uses_default_web_title(self) -> None:
        config = {
            "app": {"name": "autoexecra", "default_model_level": 2, "max_tool_rounds": 9, "command_timeout_seconds": 30, "max_output_chars": 9000, "append_board_info": False},
            "gateway": {"host": "127.0.0.1", "port": 8088, "auth_token": "abc", "session_id": "main"},
            "log": {"debug_mode": {"enabled": True, "show_llm_prompts": False, "show_llm_responses": True}},
        }

        payload = build_runtime_settings_payload(config)

        self.assertEqual(payload["gateway"]["web_title"], "Autoexecra Embedded Gateway")
        self.assertEqual(payload["app"]["max_tool_rounds"], 9)

    def test_apply_runtime_settings_removes_web_title_from_raw_gateway_config(self) -> None:
        raw_config = {
            "app": {"name": "demo", "default_model_level": 1, "max_tool_rounds": 6, "command_timeout_seconds": 20, "max_output_chars": 12000, "append_board_info": True},
            "gateway": {"host": "0.0.0.0", "port": 8080, "auth_token": "", "session_id": "main", "web_title": "custom"},
            "log": {"debug_mode": {"enabled": False, "show_llm_prompts": True, "show_llm_responses": True}},
        }

        updated = apply_runtime_settings(
            raw_config,
            {
                "app": {"name": "demo2", "max_tool_rounds": 12, "command_timeout_seconds": 40, "max_output_chars": 24000, "default_model_level": 2, "append_board_info": False},
                "gateway": {"host": "127.0.0.1", "port": 9090, "auth_token": "secret", "session_id": "ops"},
                "log": {"debug_mode": {"enabled": True, "show_llm_prompts": False, "show_llm_responses": False}},
            },
        )

        self.assertEqual(updated["app"]["name"], "demo2")
        self.assertEqual(updated["app"]["max_tool_rounds"], 12)
        self.assertEqual(updated["gateway"]["host"], "127.0.0.1")
        self.assertEqual(updated["gateway"]["port"], 9090)
        self.assertNotIn("web_title", updated["gateway"])
        self.assertTrue(updated["log"]["debug_mode"]["enabled"])


if __name__ == "__main__":
    unittest.main()
