# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 autoexecra contributors
# Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path
from typing import Any

from autoexecra.agent import AutoExecRAAgent
from autoexecra.config import get_primary_model_level, load_config, validate_config
from autoexecra.gateway import run_gateway
from autoexecra.sessions import SessionStore
from autoexecra.tools import ToolExecutor


def _configure_logging(config: dict[str, Any]) -> None:
    debug_enabled = config.get("log", {}).get("debug_mode", {}).get("enabled", False)
    logging.basicConfig(
        level=logging.DEBUG if debug_enabled else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )


def _print_json(payload: Any) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="autoexecra",
        description="Embedded Linux autoexecra gateway and agent",
    )
    parser.add_argument("--config", default="config.json", help="Path to the JSON config file")
    parser.add_argument("--model-level", type=int, default=None, help="Model level override")

    subparsers = parser.add_subparsers(dest="command", required=True)

    doctor = subparsers.add_parser("doctor", help="Validate runtime, tools, and LLM connectivity")
    doctor.add_argument("--skip-llm", action="store_true", help="Skip the LLM connectivity check")

    gateway = subparsers.add_parser("gateway", help="Run the embedded autoexecra HTTP gateway and WebChat")
    gateway.add_argument("--host", default="", help="Bind host override")
    gateway.add_argument("--port", type=int, default=0, help="Bind port override")

    oneshot = subparsers.add_parser("oneshot", help="Run a single prompt")
    oneshot.add_argument("--prompt", required=True, help="Prompt to send to the agent")

    chat = subparsers.add_parser("chat", help="Interactive chat session")
    chat.add_argument("--history-file", default="", help="Optional path for transcript persistence")

    tool = subparsers.add_parser("tool", help="Run one tool directly")
    tool.add_argument("name", help="Tool name")
    tool.add_argument("--args", default="{}", help="JSON object of tool arguments")
    tool.add_argument("--args-file", default="", help="Path to a JSON file containing tool arguments")

    sessions = subparsers.add_parser("sessions", help="Inspect persisted gateway sessions")
    sessions.add_argument("action", choices=["list", "show"], help="Session action")
    sessions.add_argument("--session-id", default="main", help="Session id for show")

    return parser


def _resolve_model_level(config: dict[str, Any], override: int | None) -> int:
    return override if override is not None else get_primary_model_level(config)


def run_chat(agent: AutoExecRAAgent, history_file: str = "") -> int:
    transcript: list[dict[str, str]] = []
    print("autoexecra interactive mode. Type 'exit' or 'quit' to stop.")
    while True:
        try:
            user_input = input("autoexecra> ").strip()
        except EOFError:
            print()
            break
        if user_input.lower() in {"exit", "quit"}:
            break
        if not user_input:
            continue
        result = agent.run(user_input, history=transcript)
        if not result.get("success"):
            print(f"ERROR: {result.get('error', 'unknown error')}")
            continue
        answer = result.get("content", "")
        print(answer)
        transcript.append({"role": "user", "content": user_input})
        transcript.append({"role": "assistant", "content": answer})

    if history_file:
        Path(history_file).write_text(json.dumps(transcript, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    config = load_config(args.config)
    if args.model_level is not None:
        ai_config = dict(config.get("ai", {}))
        ai_config["routing"] = {
            "mode": "manual",
            "selected_level": int(args.model_level),
            "auto_levels": [int(args.model_level)],
        }
        config["ai"] = ai_config
    _configure_logging(config)

    if args.command == "tool":
        executor = ToolExecutor(config)
        if args.args_file:
            tool_args = json.loads(Path(args.args_file).read_text(encoding="utf-8"))
        else:
            tool_args = json.loads(args.args)
        _print_json(executor.execute(args.name, tool_args))
        return 0

    if args.command == "sessions":
        store = SessionStore(config["app"]["data_dir"])
        if args.action == "list":
            _print_json({"ok": True, "sessions": store.list_sessions()})
            return 0
        _print_json(store.load_session(args.session_id))
        return 0

    model_level = _resolve_model_level(config, args.model_level)
    needs_llm = not (args.command in {"tool", "sessions", "gateway"} or (args.command == "doctor" and args.skip_llm))
    if needs_llm:
        validate_config(config, model_level)

    if args.command == "gateway":
        run_gateway(config, model_level=model_level, host=args.host or None, port=args.port or None)
        return 0

    agent = AutoExecRAAgent(config, model_level=model_level)

    if args.command == "doctor":
        _print_json(agent.doctor(skip_llm=args.skip_llm))
        return 0

    if args.command == "oneshot":
        result = agent.run(args.prompt)
        _print_json(result)
        return 0 if result.get("success") else 1

    if args.command == "chat":
        return run_chat(agent, history_file=args.history_file)

    parser.error(f"Unsupported command: {args.command}")
    return 2
