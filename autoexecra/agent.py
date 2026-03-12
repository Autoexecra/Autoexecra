# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 autoexecra contributors
# Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import json
from typing import Any, Dict, List

from autoexecra.ai_client import AIClient
from autoexecra.config import build_model_settings_payload, get_ai_routing
from autoexecra.tools import ToolExecutor


SYSTEM_PROMPT = """
You are autoexecra, an embedded Linux operations assistant.

Rules:
- Prefer gathering facts with tools instead of guessing.
- Verify important claims by running commands or reading files.
- Keep shell usage practical and non-destructive unless the user explicitly asks for changes.
- When you edit files, say what changed and where.
- Be concise and operationally precise.
""".strip()


def _truncate_text(value: str, limit: int = 220) -> str:
    if len(value) <= limit:
        return value
    return value[:limit] + "..."


class AutoExecRAAgent:
    def __init__(self, config: Dict[str, Any], model_level: int):
        self.config = config
        self.model_level = model_level
        self._ai_clients: Dict[int, AIClient] = {}
        self.tool_executor = ToolExecutor(config)
        self.max_tool_rounds = int(config.get("app", {}).get("max_tool_rounds", 6))

    @property
    def ai_client(self) -> AIClient:
        return self.get_ai_client(self.model_level)

    @ai_client.setter
    def ai_client(self, value: AIClient) -> None:
        self._ai_clients[self.model_level] = value

    def get_ai_client(self, model_level: int) -> AIClient:
        if model_level not in self._ai_clients:
            self._ai_clients[model_level] = AIClient(self.config, model_level=model_level)
        return self._ai_clients[model_level]

    def register_ai_client(self, model_level: int, client: AIClient) -> None:
        self._ai_clients[model_level] = client

    def model_settings_payload(self) -> Dict[str, Any]:
        return build_model_settings_payload(self.config, default_level=self.model_level)

    def _candidate_levels(self, preferred_level: int | None = None) -> List[int]:
        routing = get_ai_routing(self.config, default_level=self.model_level)
        if preferred_level is not None:
            candidates = [preferred_level]
            if routing["mode"] == "auto":
                candidates.extend(level for level in routing["auto_levels"] if level != preferred_level)
            return candidates
        if routing["mode"] == "auto":
            return list(routing["auto_levels"])
        return [int(routing["selected_level"])]

    def _client_name(self, client: Any, model_level: int) -> str:
        model_config = getattr(client, "model_config", {}) or {}
        return str(model_config.get("name") or model_config.get("model") or f"level{model_level}")

    def _emit_event(self, event_callback: Any, event_type: str, message: str, **extra: Any) -> None:
        if not callable(event_callback):
            return
        payload = {"type": event_type, "message": message}
        if extra:
            payload.update(extra)
        event_callback(payload)

    def _summarize_tool_result(self, tool_name: str, result: Dict[str, Any]) -> str:
        if not result.get("ok"):
            return f"{tool_name} 执行失败：{result.get('error') or '未知错误'}"
        if result.get("output"):
            return f"{tool_name} 完成：{_truncate_text(str(result.get('output') or '').strip())}"
        if result.get("content"):
            return f"{tool_name} 完成：{_truncate_text(str(result.get('content') or '').strip())}"
        if result.get("entries") is not None:
            return f"{tool_name} 完成：返回 {len(result.get('entries') or [])} 项。"
        return f"{tool_name} 已完成。"

    def _call_model(
        self,
        method_name: str,
        *args: Any,
        preferred_level: int | None = None,
        event_callback: Any = None,
        **kwargs: Any,
    ) -> Dict[str, Any]:
        attempts: list[Dict[str, Any]] = []
        last_result: Dict[str, Any] | None = None

        for level in self._candidate_levels(preferred_level=preferred_level):
            client = self.get_ai_client(level)
            model_name = self._client_name(client, level)
            self._emit_event(event_callback, "model_start", f"正在调用 level{level} 模型：{model_name}", level=level, model_name=model_name)
            result = getattr(client, method_name)(*args, **kwargs)
            attempts.append({"level": level, "name": model_name, "success": bool(result.get("success"))})
            if result.get("success"):
                self._emit_event(event_callback, "model_success", f"level{level} 模型已返回结果。", level=level, model_name=model_name)
                return {
                    **result,
                    "model_level": level,
                    "model_name": model_name,
                    "attempted_models": attempts,
                }
            last_result = result
            self._emit_event(
                event_callback,
                "model_error",
                f"level{level} 模型调用失败：{result.get('error') or '未知错误'}",
                level=level,
                model_name=model_name,
            )

        error_message = "All configured models failed."
        if attempts:
            details = ", ".join(f"level{item['level']}:{item['name']}" for item in attempts)
            error_message = f"All configured models failed: {details}"
        return {
            **(last_result or {"success": False, "content": "", "tool_calls": [], "finish_reason": "error"}),
            "success": False,
            "attempted_models": attempts,
            "error": f"{error_message} {((last_result or {}).get('error') or '').strip()}".strip(),
        }

    def build_messages(self, user_prompt: str, history: List[Dict[str, Any]] | None = None) -> List[Dict[str, Any]]:
        messages: List[Dict[str, Any]] = [{"role": "system", "content": SYSTEM_PROMPT}]
        if history:
            messages.extend(history)
        messages.append({"role": "user", "content": user_prompt})
        return messages

    def run(self, user_prompt: str, history: List[Dict[str, Any]] | None = None, event_callback: Any = None) -> Dict[str, Any]:
        messages = self.build_messages(user_prompt, history=history)
        preferred_level: int | None = None
        self._emit_event(event_callback, "start", "已接收消息，正在整理上下文。")
        for _ in range(self.max_tool_rounds):
            result = self._call_model(
                "call",
                messages,
                tools=self.tool_executor.tool_definitions(),
                preferred_level=preferred_level,
                event_callback=event_callback,
            )
            if not result.get("success"):
                self._emit_event(event_callback, "error", result.get("error", "模型调用失败。"))
                return result

            preferred_level = result.get("model_level", preferred_level)

            tool_calls = result.get("tool_calls", [])
            assistant_message = result.get("assistant_message", {"role": "assistant", "content": result.get("content", "")})
            if tool_calls:
                self._emit_event(event_callback, "tool_plan", f"模型准备执行 {len(tool_calls)} 个工具。")
                messages.append(assistant_message)
                for index, tool_call in enumerate(tool_calls, start=1):
                    tool_name = tool_call["function"]["name"]
                    self._emit_event(
                        event_callback,
                        "tool_start",
                        f"正在执行工具 {index}/{len(tool_calls)}：{tool_name}",
                        tool_name=tool_name,
                        arguments=tool_call["function"].get("arguments", {}),
                    )
                    tool_result = self.tool_executor.execute(
                        tool_name,
                        tool_call["function"].get("arguments", {}),
                    )
                    self._emit_event(
                        event_callback,
                        "tool_result",
                        self._summarize_tool_result(tool_name, tool_result),
                        tool_name=tool_name,
                        ok=bool(tool_result.get("ok")),
                    )
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": tool_call["id"],
                            "content": json.dumps(tool_result, ensure_ascii=False),
                        }
                    )
                continue

            self._emit_event(event_callback, "final", "模型已生成最终答复。")
            return {
                **result,
                "messages": messages + [assistant_message],
            }

        self._emit_event(event_callback, "error", f"达到最大工具轮次：{self.max_tool_rounds}")
        return {
            "success": False,
            "content": "",
            "tool_calls": [],
            "finish_reason": "max_tool_rounds",
            "error": f"Reached max tool rounds: {self.max_tool_rounds}",
        }

    def doctor(self, skip_llm: bool = False) -> Dict[str, Any]:
        tool_executor = self.tool_executor
        system_status = tool_executor.execute("get_system_status", {})
        shell_status = tool_executor.execute(
            "run_shell_command",
            {"command": "python3 --version || python --version", "timeout_seconds": 10},
        )
        expected_token = "AUTOEXECRA_OK"
        llm_status = {
            "success": True,
            "skipped": True,
            "content": "LLM health check skipped by request.",
        }
        if not skip_llm:
            llm_status = self._call_model(
                "call_simple",
                system_prompt=(
                    "You are performing an API connectivity self-check. "
                    "Reply with exactly AUTOEXECRA_OK. Do not explain. Do not add markdown."
                ),
                user_prompt="Return exactly AUTOEXECRA_OK.",
                temperature=0,
                max_tokens=16,
                stream=False,
                append_board_info=False,
            )
            normalized_content = (llm_status.get("content") or "").strip()
            llm_status["expected_content"] = expected_token
            llm_status["exact_match"] = normalized_content == expected_token
            if llm_status.get("success") and normalized_content != expected_token:
                llm_status["success"] = False
                llm_status["error"] = (
                    f"Unexpected health check response: expected {expected_token!r}, got {normalized_content!r}"
                )
        return {
            "system_status": system_status,
            "shell_status": shell_status,
            "llm_status": llm_status,
        }
