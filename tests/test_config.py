import json
from pathlib import Path

from src.config import get_config_value, load_config, parse_config_value, sanitize_config, set_config_value


def test_load_config_resolves_copilot_token_and_sanitizes(tmp_path: Path) -> None:
    copilot_file = tmp_path / "copilot.json"
    copilot_file.write_text(
        json.dumps(
            {
                "copilot_tokens": {"https://github.com:tester": "secret-token"},
                "last_logged_in_user": {"host": "https://github.com", "login": "tester"},
            }
        ),
        encoding="utf-8",
    )
    config_file = tmp_path / "config.json"
    config_file.write_text(
        json.dumps(
            {
                "providers": {
                    "github_models_gpt5mini": {
                        "api_key": "",
                        "api_key_command": "",
                        "copilot_config_path": str(copilot_file),
                    }
                }
            }
        ),
        encoding="utf-8",
    )

    config = load_config(str(config_file))
    assert config["providers"]["github_models_gpt5mini"]["api_key"] == "secret-token"
    assert config["providers"]["github_models_gpt5mini"]["credential_source"].startswith("copilot_config:")

    sanitized = sanitize_config(config)
    assert sanitized["providers"]["github_models_gpt5mini"]["api_key"] == "<redacted>"


def test_set_and_get_config_value() -> None:
    payload = {}
    set_config_value(payload, "skills.entries.basic_env.enabled", False)
    assert get_config_value(payload, "skills.entries.basic_env.enabled") is False
    assert parse_config_value("true") is True
    assert parse_config_value("[1, 2]") == [1, 2]
