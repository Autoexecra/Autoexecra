# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 autoexecra contributors
# Licensed under the Apache License, Version 2.0.

import unittest

from autoexecra.agent import AutoExecRAAgent


class FakeAIClient:
    def __init__(self, *args, **kwargs):
        self.calls = 0

    def call(self, messages, tools=None, temperature=None, max_tokens=None, stream=False):
        self.calls += 1
        if self.calls == 1:
            return {
                "success": True,
                "content": "",
                "tool_calls": [
                    {
                        "id": "call-1",
                        "type": "function",
                        "function": {
                            "name": "get_system_status",
                            "arguments": {},
                        },
                    }
                ],
                "assistant_message": {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {
                            "id": "call-1",
                            "type": "function",
                            "function": {"name": "get_system_status", "arguments": "{}"},
                        }
                    ],
                },
            }
        return {
            "success": True,
            "content": "Board status collected.",
            "tool_calls": [],
            "assistant_message": {"role": "assistant", "content": "Board status collected."},
        }

    def call_simple(self, system_prompt, user_prompt, **kwargs):
        return {"success": True, "content": "AUTOEXECRA_OK"}


class DriftAIClient(FakeAIClient):
    def call_simple(self, system_prompt, user_prompt, **kwargs):
        return {"success": True, "content": "not-the-token"}


class FailingAIClient(FakeAIClient):
    def call(self, messages, tools=None, temperature=None, max_tokens=None, stream=False):
        return {"success": False, "error": "connection failed"}

    def call_simple(self, system_prompt, user_prompt, **kwargs):
        return {"success": False, "error": "connection failed"}


class AgentTests(unittest.TestCase):
    def test_agent_completes_tool_loop(self) -> None:
        config = {
            "app": {
                "workspace_root": ".",
                "max_tool_rounds": 3,
                "command_timeout_seconds": 5,
                "max_output_chars": 4000,
            },
            "ai": {"level1": {"api_key": "x", "model": "demo", "base_url": "https://example.com", "temperature": 0.1, "max_tokens": 1024}},
        }
        agent = AutoExecRAAgent(config, model_level=1)
        agent.ai_client = FakeAIClient()
        result = agent.run("Check the board")
        self.assertTrue(result["success"])
        self.assertEqual(result["content"], "Board status collected.")

    def test_doctor_requires_exact_healthcheck_token(self) -> None:
        config = {
            "app": {
                "workspace_root": ".",
                "max_tool_rounds": 3,
                "command_timeout_seconds": 5,
                "max_output_chars": 4000,
            },
            "ai": {"level1": {"api_key": "x", "model": "demo", "base_url": "https://example.com", "temperature": 0.1, "max_tokens": 1024}},
        }
        agent = AutoExecRAAgent(config, model_level=1)
        agent.ai_client = DriftAIClient()

        result = agent.doctor(skip_llm=False)

        self.assertFalse(result["llm_status"]["success"])
        self.assertFalse(result["llm_status"]["exact_match"])
        self.assertIn("Unexpected health check response", result["llm_status"]["error"])

    def test_doctor_accepts_exact_healthcheck_token(self) -> None:
        config = {
            "app": {
                "workspace_root": ".",
                "max_tool_rounds": 3,
                "command_timeout_seconds": 5,
                "max_output_chars": 4000,
            },
            "ai": {"level1": {"api_key": "x", "model": "demo", "base_url": "https://example.com", "temperature": 0.1, "max_tokens": 1024}},
        }
        agent = AutoExecRAAgent(config, model_level=1)
        agent.ai_client = FakeAIClient()

        result = agent.doctor(skip_llm=False)

        self.assertTrue(result["llm_status"]["success"])
        self.assertTrue(result["llm_status"]["exact_match"])
        self.assertEqual(result["llm_status"]["expected_content"], "AUTOEXECRA_OK")

    def test_agent_auto_fallback_switches_to_next_model(self) -> None:
        config = {
            "app": {
                "workspace_root": ".",
                "max_tool_rounds": 3,
                "command_timeout_seconds": 5,
                "max_output_chars": 4000,
                "default_model_level": 1,
            },
            "ai": {
                "routing": {"mode": "auto", "selected_level": 1, "auto_levels": [1, 2]},
                "level1": {"api_key": "x", "model": "demo-1", "base_url": "https://example.com", "temperature": 0.1, "max_tokens": 1024},
                "level2": {"api_key": "x", "model": "demo-2", "base_url": "https://example.com", "temperature": 0.1, "max_tokens": 1024},
            },
        }
        agent = AutoExecRAAgent(config, model_level=1)
        agent.register_ai_client(1, FailingAIClient())
        agent.register_ai_client(2, FakeAIClient())

        result = agent.run("Check the board")

        self.assertTrue(result["success"])
        self.assertEqual(result["model_level"], 2)
        self.assertEqual(result["content"], "Board status collected.")


if __name__ == "__main__":
    unittest.main()