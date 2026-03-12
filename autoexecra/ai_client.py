# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 autoexecra contributors
# Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import json
import logging
from typing import Any, Dict, List, Optional

import httpx
from openai import OpenAI

from autoexecra.board_info import append_board_info_to_system_prompt

logger = logging.getLogger(__name__)


class AIClient:
    """Unified LLM client with optional tool calling and thinking mode."""

    def __init__(self, config: Dict[str, Any], model_level: int = 1):
        self.config = config
        self.model_level = model_level
        self.model_config = config.get("ai", {}).get(f"level{model_level}", {})
        self.debug_config = config.get("log", {}).get("debug_mode", {})
        self.debug_enabled = self.debug_config.get("enabled", False)
        self.show_prompts = self.debug_config.get("show_llm_prompts", True)
        self.show_responses = self.debug_config.get("show_llm_responses", True)

        httpx_client = httpx.Client(verify=True, trust_env=False, timeout=120.0)
        self.client = OpenAI(
            api_key=self.model_config.get("api_key"),
            base_url=self.model_config.get("base_url"),
            http_client=httpx_client,
        )

        logger.info(
            "AI client initialized: %s (level %s)",
            self.model_config.get("name", "unknown"),
            model_level,
        )

    def call(
        self,
        messages: List[Dict[str, Any]],
        tools: Optional[List[Dict[str, Any]]] = None,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        stream: bool = False,
        append_board_info: bool = True,
    ) -> Dict[str, Any]:
        final_messages = [dict(message) for message in messages]
        if append_board_info:
            for idx, message in enumerate(final_messages):
                if message.get("role") == "system":
                    final_messages[idx] = {
                        **message,
                        "content": append_board_info_to_system_prompt(message.get("content", ""), self.config),
                    }
                    break
            else:
                final_messages.insert(
                    0,
                    {
                        "role": "system",
                        "content": append_board_info_to_system_prompt(
                            "You are autoexecra, an embedded Linux operations expert.", self.config
                        ),
                    },
                )

        params: Dict[str, Any] = {
            "model": self.model_config.get("model"),
            "messages": final_messages,
            "temperature": temperature if temperature is not None else self.model_config.get("temperature", 0.1),
            "max_tokens": max_tokens if max_tokens is not None else self.model_config.get("max_tokens", 8192),
            "stream": stream,
        }

        if tools:
            params["tools"] = tools
            params["tool_choice"] = "auto"

        if self.model_config.get("enable_thinking", False):
            params["extra_body"] = {"enable_thinking": True}

        try:
            if stream:
                return self._stream_call(params)

            if self.debug_enabled and self.show_prompts:
                logger.debug("LLM request: %s", json.dumps(params, ensure_ascii=False, default=str)[:4000])

            response = self.client.chat.completions.create(**params)
            choice = response.choices[0]
            message = choice.message
            thinking_content = getattr(message, "reasoning_content", None) or ""
            content = message.content or ""
            raw_tool_calls = []
            parsed_tool_calls = []

            if getattr(message, "tool_calls", None):
                for tool_call in message.tool_calls:
                    raw_tool_calls.append(
                        {
                            "id": tool_call.id,
                            "type": tool_call.type,
                            "function": {
                                "name": tool_call.function.name,
                                "arguments": tool_call.function.arguments,
                            },
                        }
                    )
                    try:
                        arguments = json.loads(tool_call.function.arguments)
                    except json.JSONDecodeError:
                        arguments = tool_call.function.arguments
                    parsed_tool_calls.append(
                        {
                            "id": tool_call.id,
                            "type": tool_call.type,
                            "function": {
                                "name": tool_call.function.name,
                                "arguments": arguments,
                            },
                        }
                    )

            result = {
                "success": True,
                "content": content,
                "thinking_content": thinking_content,
                "tool_calls": parsed_tool_calls,
                "finish_reason": choice.finish_reason,
                "usage": {
                    "prompt_tokens": getattr(response.usage, "prompt_tokens", 0),
                    "completion_tokens": getattr(response.usage, "completion_tokens", 0),
                    "total_tokens": getattr(response.usage, "total_tokens", 0),
                },
                "assistant_message": {
                    "role": "assistant",
                    "content": content,
                    "tool_calls": raw_tool_calls,
                },
            }
            if self.debug_enabled and self.show_responses:
                logger.debug("LLM response: %s", json.dumps(result, ensure_ascii=False, default=str)[:4000])
            return result
        except Exception as exc:
            logger.exception("LLM call failed")
            return {
                "success": False,
                "content": "",
                "thinking_content": "",
                "tool_calls": [],
                "finish_reason": "error",
                "usage": {},
                "error": f"LLM call failed: {exc}",
            }

    def _stream_call(self, params: Dict[str, Any]) -> Dict[str, Any]:
        content_parts: list[str] = []
        thinking_parts: list[str] = []
        tool_calls_map: Dict[int, Dict[str, Any]] = {}

        try:
            response = self.client.chat.completions.create(**params)
            for chunk in response:
                if not chunk.choices:
                    continue
                delta = chunk.choices[0].delta
                if getattr(delta, "reasoning_content", None):
                    thinking_parts.append(delta.reasoning_content)
                if getattr(delta, "content", None):
                    content_parts.append(delta.content)
                if getattr(delta, "tool_calls", None):
                    for tool_call in delta.tool_calls:
                        index = tool_call.index
                        tool_calls_map.setdefault(
                            index,
                            {
                                "id": tool_call.id or "",
                                "type": "function",
                                "function": {"name": "", "arguments": ""},
                            },
                        )
                        if tool_call.function and tool_call.function.name:
                            tool_calls_map[index]["function"]["name"] = tool_call.function.name
                        if tool_call.function and tool_call.function.arguments:
                            tool_calls_map[index]["function"]["arguments"] += tool_call.function.arguments

            parsed_tool_calls = []
            raw_tool_calls = list(tool_calls_map.values())
            for tool_call in raw_tool_calls:
                arguments = tool_call["function"]["arguments"]
                try:
                    parsed_arguments = json.loads(arguments)
                except json.JSONDecodeError:
                    parsed_arguments = arguments
                parsed_tool_calls.append(
                    {
                        "id": tool_call["id"],
                        "type": tool_call["type"],
                        "function": {
                            "name": tool_call["function"]["name"],
                            "arguments": parsed_arguments,
                        },
                    }
                )

            return {
                "success": True,
                "content": "".join(content_parts),
                "thinking_content": "".join(thinking_parts),
                "tool_calls": parsed_tool_calls,
                "finish_reason": "stop",
                "usage": {},
                "assistant_message": {
                    "role": "assistant",
                    "content": "".join(content_parts),
                    "tool_calls": raw_tool_calls,
                },
            }
        except Exception as exc:
            logger.exception("Streaming LLM call failed")
            return {
                "success": False,
                "content": "",
                "thinking_content": "",
                "tool_calls": [],
                "finish_reason": "error",
                "usage": {},
                "error": f"Streaming LLM call failed: {exc}",
            }

    def call_simple(self, system_prompt: str, user_prompt: str, **kwargs: Any) -> Dict[str, Any]:
        return self.call(
            [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            **kwargs,
        )
