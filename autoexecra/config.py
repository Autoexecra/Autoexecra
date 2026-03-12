# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 autoexecra contributors
# Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Dict


DEFAULT_CONFIG: Dict[str, Any] = {
    "app": {
        "name": "autoexecra",
        "workspace_root": ".",
        "data_dir": ".autoexecra-data",
        "default_model_level": 1,
        "max_tool_rounds": 6,
        "command_timeout_seconds": 20,
        "max_output_chars": 12000,
        "append_board_info": True,
    },
    "gateway": {
        "host": "0.0.0.0",
        "port": 8080,
        "auth_token": "",
        "session_id": "main",
        "web_title": "Autoexecra Embedded Gateway",
    },
    "log": {
        "debug_mode": {
            "enabled": False,
            "show_llm_prompts": True,
            "show_llm_responses": True,
        }
    },
    "ai": {},
}
LEVEL_KEY_PATTERN = re.compile(r"^level(\d+)$")


def _deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    merged = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def _resolve_env_markers(value: Any) -> Any:
    if isinstance(value, dict):
        resolved = {key: _resolve_env_markers(item) for key, item in value.items()}
        api_key_env = resolved.get("api_key_env")
        api_key = resolved.get("api_key")
        if api_key == "replace-with-your-api-key":
            resolved["api_key"] = ""
        if api_key_env and not resolved.get("api_key"):
            if isinstance(api_key_env, str) and api_key_env.startswith("sk-"):
                resolved["api_key"] = api_key_env
            else:
                resolved["api_key"] = os.getenv(api_key_env, "")
        if not resolved.get("api_key"):
            resolved["api_key"] = os.getenv("AUTOEXECRA_API_KEY", "")
        return resolved
    if isinstance(value, list):
        return [_resolve_env_markers(item) for item in value]
    if isinstance(value, str) and value.startswith("${") and value.endswith("}"):
        return os.getenv(value[2:-1], "")
    return value


def list_model_levels(config: Dict[str, Any]) -> list[int]:
    levels: list[int] = []
    for key, value in config.get("ai", {}).items():
        if not isinstance(value, dict):
            continue
        match = LEVEL_KEY_PATTERN.match(key)
        if match:
            levels.append(int(match.group(1)))
    return sorted(set(levels))


def get_ai_routing(config: Dict[str, Any], default_level: int | None = None) -> Dict[str, Any]:
    available_levels = list_model_levels(config)
    fallback_level = default_level or int(config.get("app", {}).get("default_model_level", 1))
    routing = config.get("ai", {}).get("routing", {})
    if not isinstance(routing, dict):
        routing = {}

    mode = "auto" if routing.get("mode") == "auto" else "manual"
    selected_level = routing.get("selected_level", fallback_level)
    try:
        selected_level = int(selected_level)
    except (TypeError, ValueError):
        selected_level = fallback_level

    auto_levels: list[int] = []
    for raw_level in routing.get("auto_levels", []) or []:
        try:
            level = int(raw_level)
        except (TypeError, ValueError):
            continue
        if level in available_levels and level not in auto_levels:
            auto_levels.append(level)

    if not auto_levels:
        auto_levels = available_levels.copy()

    if available_levels:
        if selected_level not in available_levels:
            selected_level = auto_levels[0] if auto_levels else available_levels[0]
    else:
        auto_levels = [selected_level]

    return {
        "mode": mode,
        "selected_level": selected_level,
        "auto_levels": auto_levels,
        "available_levels": available_levels,
    }


def get_primary_model_level(config: Dict[str, Any], default_level: int | None = None) -> int:
    routing = get_ai_routing(config, default_level=default_level)
    if routing["mode"] == "auto":
        auto_levels = routing.get("auto_levels", [])
        if auto_levels:
            return int(auto_levels[0])
    return int(routing["selected_level"])


def build_model_settings_payload(
    config: Dict[str, Any],
    default_level: int | None = None,
    include_secrets: bool = True,
) -> Dict[str, Any]:
    routing = get_ai_routing(config, default_level=default_level)
    models: list[Dict[str, Any]] = []
    for level in routing["available_levels"]:
        model_config = dict(config.get("ai", {}).get(f"level{level}", {}))
        entry = {
            "level": level,
            "key": f"level{level}",
            "name": model_config.get("name", f"Model {level}"),
            "provider": model_config.get("provider", ""),
            "model": model_config.get("model", ""),
            "base_url": model_config.get("base_url", ""),
            "temperature": model_config.get("temperature", 0.1),
            "max_tokens": model_config.get("max_tokens", 8192),
            "enable_thinking": bool(model_config.get("enable_thinking", False)),
            "selected": level == routing["selected_level"],
            "included_in_auto": level in routing["auto_levels"],
        }
        if include_secrets:
            entry["api_key"] = model_config.get("api_key", "")
            entry["api_key_env"] = model_config.get("api_key_env", "")
        else:
            entry["has_api_key"] = bool(model_config.get("api_key"))
            entry["api_key_env"] = model_config.get("api_key_env", "")
        models.append(entry)
    return {
        "routing": routing,
        "models": models,
    }


def build_runtime_settings_payload(config: Dict[str, Any]) -> Dict[str, Any]:
    app_section = config.get("app", {})
    gateway_section = config.get("gateway", {})
    debug_mode = config.get("log", {}).get("debug_mode", {})
    return {
        "app": {
            "name": app_section.get("name", "autoexecra"),
            "default_model_level": int(app_section.get("default_model_level", 1)),
            "max_tool_rounds": int(app_section.get("max_tool_rounds", 6)),
            "command_timeout_seconds": int(app_section.get("command_timeout_seconds", 20)),
            "max_output_chars": int(app_section.get("max_output_chars", 12000)),
            "append_board_info": bool(app_section.get("append_board_info", True)),
        },
        "gateway": {
            "host": str(gateway_section.get("host", "0.0.0.0") or "0.0.0.0"),
            "port": int(gateway_section.get("port", 8080)),
            "auth_token": str(gateway_section.get("auth_token", "") or ""),
            "session_id": str(gateway_section.get("session_id", "main") or "main"),
            "web_title": "Autoexecra Embedded Gateway",
        },
        "log": {
            "debug_mode": {
                "enabled": bool(debug_mode.get("enabled", False)),
                "show_llm_prompts": bool(debug_mode.get("show_llm_prompts", True)),
                "show_llm_responses": bool(debug_mode.get("show_llm_responses", True)),
            }
        },
        "meta": {
            "restart_required_fields": ["gateway.host", "gateway.port"],
        },
    }


def apply_runtime_settings(raw_config: Dict[str, Any], payload: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValueError("Settings payload must be a JSON object.")

    app_payload = payload.get("app", {})
    gateway_payload = payload.get("gateway", {})
    log_payload = payload.get("log", {})
    debug_payload = log_payload.get("debug_mode", {}) if isinstance(log_payload, dict) else {}

    raw_app = dict(raw_config.get("app", {}))
    raw_gateway = dict(raw_config.get("gateway", {}))
    raw_log = dict(raw_config.get("log", {}))
    raw_debug = dict(raw_log.get("debug_mode", {}))

    if isinstance(app_payload, dict):
        raw_app.update(
            {
                "name": str(app_payload.get("name") or raw_app.get("name") or "autoexecra").strip(),
                "default_model_level": _coerce_int(app_payload.get("default_model_level"), int(raw_app.get("default_model_level", 1))),
                "max_tool_rounds": _coerce_int(app_payload.get("max_tool_rounds"), int(raw_app.get("max_tool_rounds", 6))),
                "command_timeout_seconds": _coerce_int(app_payload.get("command_timeout_seconds"), int(raw_app.get("command_timeout_seconds", 20))),
                "max_output_chars": _coerce_int(app_payload.get("max_output_chars"), int(raw_app.get("max_output_chars", 12000))),
                "append_board_info": bool(app_payload.get("append_board_info", raw_app.get("append_board_info", True))),
            }
        )

    if isinstance(gateway_payload, dict):
        raw_gateway.update(
            {
                "host": str(gateway_payload.get("host") or raw_gateway.get("host") or "0.0.0.0").strip(),
                "port": _coerce_int(gateway_payload.get("port"), int(raw_gateway.get("port", 8080))),
                "auth_token": str(gateway_payload.get("auth_token") or ""),
                "session_id": str(gateway_payload.get("session_id") or raw_gateway.get("session_id") or "main").strip(),
            }
        )
        raw_gateway.pop("web_title", None)

    if isinstance(debug_payload, dict):
        raw_debug.update(
            {
                "enabled": bool(debug_payload.get("enabled", raw_debug.get("enabled", False))),
                "show_llm_prompts": bool(debug_payload.get("show_llm_prompts", raw_debug.get("show_llm_prompts", True))),
                "show_llm_responses": bool(debug_payload.get("show_llm_responses", raw_debug.get("show_llm_responses", True))),
            }
        )
    raw_log["debug_mode"] = raw_debug

    raw_config["app"] = raw_app
    raw_config["gateway"] = raw_gateway
    raw_config["log"] = raw_log
    return raw_config


def _coerce_float(value: Any, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _coerce_int(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def apply_model_settings(raw_config: Dict[str, Any], payload: Dict[str, Any], default_level: int | None = None) -> Dict[str, Any]:
    ai_section = dict(raw_config.get("ai", {}))
    preserved = {
        key: value
        for key, value in ai_section.items()
        if key != "routing" and not LEVEL_KEY_PATTERN.match(key)
    }

    models_payload = payload.get("models")
    if not isinstance(models_payload, list) or not models_payload:
        raise ValueError("At least one model must be configured.")

    used_levels: set[int] = set()
    next_level = 1
    normalized_models: list[tuple[int, Dict[str, Any]]] = []

    for item in models_payload:
        if not isinstance(item, dict):
            continue
        requested_level = item.get("level")
        try:
            level = int(requested_level)
        except (TypeError, ValueError):
            while next_level in used_levels:
                next_level += 1
            level = next_level
        if level <= 0 or level in used_levels:
            while next_level in used_levels:
                next_level += 1
            level = next_level
        used_levels.add(level)

        normalized_entry = {
            "name": str(item.get("name") or f"Model {level}").strip(),
            "provider": str(item.get("provider") or "").strip(),
            "model": str(item.get("model") or "").strip(),
            "base_url": str(item.get("base_url") or "").strip(),
            "api_key": str(item.get("api_key") or "").strip(),
            "temperature": _coerce_float(item.get("temperature"), 0.1),
            "max_tokens": _coerce_int(item.get("max_tokens"), 8192),
            "enable_thinking": bool(item.get("enable_thinking", False)),
        }
        api_key_env = str(item.get("api_key_env") or "").strip()
        if api_key_env:
            normalized_entry["api_key_env"] = api_key_env
        normalized_models.append((level, normalized_entry))

    normalized_models.sort(key=lambda item: item[0])
    available_levels = [level for level, _ in normalized_models]

    routing_payload = payload.get("routing", {})
    if not isinstance(routing_payload, dict):
        routing_payload = {}
    mode = "auto" if routing_payload.get("mode") == "auto" else "manual"
    selected_level = _coerce_int(routing_payload.get("selected_level"), default_level or available_levels[0])
    if selected_level not in available_levels:
        selected_level = available_levels[0]

    auto_levels: list[int] = []
    for raw_level in routing_payload.get("auto_levels", []) or []:
        level = _coerce_int(raw_level, -1)
        if level in available_levels and level not in auto_levels:
            auto_levels.append(level)
    if not auto_levels:
        auto_levels = available_levels.copy()

    updated_ai = dict(preserved)
    updated_ai["routing"] = {
        "mode": mode,
        "selected_level": selected_level,
        "auto_levels": auto_levels,
    }
    for level, model_config in normalized_models:
        updated_ai[f"level{level}"] = model_config

    raw_config["ai"] = updated_ai
    return raw_config


def save_raw_config(path: str | Path, raw_config: Dict[str, Any]) -> None:
    config_path = Path(path)
    config_path.write_text(json.dumps(raw_config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load_config(path: str | Path) -> Dict[str, Any]:
    config_path = Path(path)
    if not config_path.exists():
        raise FileNotFoundError(f"Config file not found: {config_path}")

    raw = json.loads(config_path.read_text(encoding="utf-8"))
    config = _deep_merge(DEFAULT_CONFIG, raw)
    config = _resolve_env_markers(config)
    config["app"]["workspace_root"] = str(
        (config_path.parent / config["app"].get("workspace_root", ".")).resolve()
    )
    config["app"]["data_dir"] = str(
        (config_path.parent / config["app"].get("data_dir", ".autoexecra-data")).resolve()
    )
    config["_meta"] = {
        "config_path": str(config_path.resolve()),
    }
    return config


def validate_config(config: Dict[str, Any], model_level: int) -> None:
    model_config = config.get("ai", {}).get(f"level{model_level}", {})
    required = ["model", "base_url", "temperature", "max_tokens"]
    missing = [key for key in required if key not in model_config]
    if missing:
        raise ValueError(f"Missing model configuration keys for level{model_level}: {missing}")
    if not model_config.get("api_key"):
        raise ValueError(
            "API key is missing. Set api_key in config or provide api_key_env or AUTOEXECRA_API_KEY."
        )
