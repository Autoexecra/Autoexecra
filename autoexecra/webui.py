# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 autoexecra contributors
# Licensed under the Apache License, Version 2.0.

from __future__ import annotations

from functools import lru_cache
from html import escape
from pathlib import Path


ASSET_DIR = Path(__file__).with_name("webui_static")


def _read_asset(name: str) -> str:
    return (ASSET_DIR / name).read_text(encoding="utf-8")


def _render_page(template_name: str, script_name: str, title: str) -> str:
    template = _read_asset(template_name)
    stylesheet = _read_asset("base.css")
    script = _read_asset(script_name)
    return (
        template.replace("__TITLE__", escape(title))
        .replace("__STYLE__", stylesheet)
        .replace("__SCRIPT__", script)
    )


@lru_cache(maxsize=8)
def render_webchat_html(title: str) -> str:
    return _render_page("chat.html", "chat.js", title)


@lru_cache(maxsize=8)
def render_model_config_html(title: str) -> str:
    return _render_page("models.html", "models.js", title)


@lru_cache(maxsize=8)
def render_runtime_settings_html(title: str) -> str:
    return _render_page("settings.html", "settings.js", title)
