from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any, Dict


COPILOT_CONFIG_PATH = Path(os.getenv("EMBEDDED_AGENT_COPILOT_CONFIG", "~/.copilot/config.json")).expanduser()


DEFAULT_CONFIG: Dict[str, Any] = {
    "agent": {
        "workspace": "./runtime",
        "skills_dir": "./skills",
        "examples_skills_dir": "./examples/skills",
        "reports_dir": "./reports",
        "catalogs_dir": "./catalogs",
        "plugins_dir": "./plugins",
        "history_limit": 20,
        "default_failure_skills": ["failure_diagnostics"],
    },
    "plugins": {
        "entries": {
            "failure_diagnostics": {"enabled": True},
        }
    },
    "skills": {
        "entries": {
            "basic_env": {"enabled": True},
            "failure_diagnostics": {"enabled": True},
            "filesystem_prep": {"enabled": True},
            "network_snapshot": {"enabled": True},
            "process_snapshot": {"enabled": True},
            "procfs_snapshot": {"enabled": True},
            "python_runtime": {"enabled": True},
            "shell_tools": {"enabled": True},
            "archive_tools": {"enabled": True},
            "workspace_cleanup": {"enabled": True},
            "remote-iperf": {"enabled": True},
            "ssh-helper": {"enabled": True},
            "permissions-audit": {"enabled": True},
            "performance-probe": {"enabled": True},
            "stability-guard": {"enabled": True},
            "gpio-probe": {"enabled": True},
            "i2c-probe": {"enabled": True},
            "uart-probe": {"enabled": True},
        }
    },
    "targets": {
        "entries": {
            "local": {
                "type": "local",
                "enabled": True,
                "workspace": ".",
            },
            "helper_ssh": {
                "type": "ssh",
                "enabled": False,
                "host": "",
                "port": 22,
                "username": "root",
                "identity_file": "",
                "workspace": "/tmp/embedded-agent-helper",
                "options": ["-o", "BatchMode=yes"],
            },
        }
    },
    "execution": {
        "stop_on_failure": False,
        "auto_collect_diagnostics": True,
    },
    "routing": {
        "complexity_hard_threshold": 8,
        "failure_bias": True,
        "prefer_free_models": True,
        "model_probe_prompt": "Reply exactly with OK.",
    },
    "models": {
        "planner": ["github_models_gpt5mini", "siliconflow_deepseek_v3", "siliconflow_qwen_free"],
        "tester": ["github_models_gpt5mini", "siliconflow_qwen_free", "siliconflow_deepseek_v3"],
        "validator": ["github_models_gpt5mini", "siliconflow_qwen_free"],
        "reporter": ["github_models_gpt5mini", "siliconflow_deepseek_v3"],
        "skill": ["github_models_gpt5mini", "siliconflow_qwen_free"],
    },
    "providers": {
        "github_models_gpt5mini": {
            "provider": "github_models",
            "base_url": "https://models.inference.ai.azure.com",
            "model": "gpt-5-mini",
            "enabled": True,
            "api_key": "",
            "api_key_env": "GITHUB_TOKEN",
            "api_key_command": "gh auth token",
            "api_key_from_copilot_config": True,
            "temperature": 0,
            "max_tokens": 4096,
            "max_tokens_param": "max_completion_tokens",
            "free_tier": True,
            "capability_score": 4,
            "reliability_score": 4,
        },
        "siliconflow_deepseek_v3": {
            "provider": "siliconflow",
            "base_url": "https://api.siliconflow.cn/v1",
            "model": "Pro/deepseek-ai/DeepSeek-V3.2",
            "enabled": True,
            "api_key": "",
            "api_key_env": "EMBEDDED_AGENT_SILICONFLOW_API_KEY",
            "temperature": 0,
            "max_tokens": 4096,
            "free_tier": False,
            "capability_score": 5,
            "reliability_score": 5,
        },
        "siliconflow_qwen_free": {
            "provider": "siliconflow",
            "base_url": "https://api.siliconflow.cn/v1",
            "model": "deepseek-ai/DeepSeek-R1-0528-Qwen3-8B",
            "enabled": True,
            "api_key": "",
            "api_key_env": "EMBEDDED_AGENT_SILICONFLOW_API_KEY",
            "temperature": 0,
            "max_tokens": 4096,
            "free_tier": True,
            "capability_score": 3,
            "reliability_score": 3,
        },
    },
}


def _deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    merged = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def load_raw_config(path: str) -> Dict[str, Any]:
    file_path = Path(path)
    if file_path.exists():
        return json.loads(file_path.read_text(encoding="utf-8"))
    return {}


def save_raw_config(path: str, payload: Dict[str, Any]) -> None:
    file_path = Path(path)
    file_path.parent.mkdir(parents=True, exist_ok=True)
    file_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def build_effective_config(raw: Dict[str, Any]) -> Dict[str, Any]:
    config = _deep_merge(DEFAULT_CONFIG, raw)

    for _, provider_cfg in config.get("providers", {}).items():
        provider_cfg.setdefault("credential_source", "")
        env_key = provider_cfg.get("api_key_env")
        if env_key and os.getenv(env_key):
            provider_cfg["api_key"] = os.getenv(env_key)
            provider_cfg["credential_source"] = f"env:{env_key}"
            continue
        command = str(provider_cfg.get("api_key_command", "")).strip()
        if command and not provider_cfg.get("api_key"):
            try:
                completed = subprocess.run(
                    command,
                    shell=True,
                    check=True,
                    capture_output=True,
                    text=True,
                )
                provider_cfg["api_key"] = completed.stdout.strip()
                provider_cfg["credential_source"] = f"command:{command}"
            except Exception:
                pass
        if provider_cfg.get("api_key"):
            continue
        if provider_cfg.get("api_key_from_copilot_config"):
            token = _load_copilot_token(provider_cfg)
            if token:
                provider_cfg["api_key"] = token
                provider_cfg["credential_source"] = f"copilot_config:{COPILOT_CONFIG_PATH}"
    return config


def load_config(path: str) -> Dict[str, Any]:
    return build_effective_config(load_raw_config(path))


def _load_copilot_token(provider_cfg: Dict[str, Any]) -> str:
    config_path = Path(str(provider_cfg.get("copilot_config_path", COPILOT_CONFIG_PATH))).expanduser()
    if not config_path.exists():
        return ""
    try:
        payload = json.loads(config_path.read_text(encoding="utf-8"))
    except Exception:
        return ""

    last_user = payload.get("last_logged_in_user", {})
    host = str(provider_cfg.get("copilot_host") or last_user.get("host") or "https://github.com")
    login = str(provider_cfg.get("copilot_login") or last_user.get("login") or "")
    tokens = payload.get("copilot_tokens", {})
    if host and login:
        candidate = tokens.get(f"{host}:{login}", "")
        if candidate:
            return str(candidate)
    for value in tokens.values():
        if value:
            return str(value)
    return ""


def get_config_value(config: Dict[str, Any], dotted_key: str):
    current = config
    for part in [item for item in dotted_key.split(".") if item]:
        if not isinstance(current, dict) or part not in current:
            raise KeyError(dotted_key)
        current = current[part]
    return current


def parse_config_value(raw_value: str):
    candidate = raw_value.strip()
    if candidate == "":
        return ""
    try:
        return json.loads(candidate)
    except json.JSONDecodeError:
        lowered = candidate.lower()
        if lowered == "true":
            return True
        if lowered == "false":
            return False
        if lowered == "null":
            return None
        return raw_value


def set_config_value(config: Dict[str, Any], dotted_key: str, value) -> Dict[str, Any]:
    current = config
    parts = [item for item in dotted_key.split(".") if item]
    if not parts:
        raise KeyError("empty config key")
    for part in parts[:-1]:
        if part not in current or not isinstance(current[part], dict):
            current[part] = {}
        current = current[part]
    current[parts[-1]] = value
    return config


def sanitize_config(config: Dict[str, Any]) -> Dict[str, Any]:
    def _walk(value):
        if isinstance(value, dict):
            redacted: Dict[str, Any] = {}
            for key, inner in value.items():
                lowered = key.lower()
                if lowered in {"api_key", "token", "password", "secret"}:
                    redacted[key] = "<redacted>" if inner else ""
                elif lowered == "copilot_tokens":
                    redacted[key] = {token_key: "<redacted>" for token_key in inner}
                else:
                    redacted[key] = _walk(inner)
            return redacted
        if isinstance(value, list):
            return [_walk(item) for item in value]
        return value

    return _walk(config)
