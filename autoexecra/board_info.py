# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 autoexecra contributors
# Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import os
import platform
import shutil
import socket
import subprocess
from pathlib import Path
from typing import Dict


def _safe_run(command: list[str]) -> str:
    try:
        completed = subprocess.run(
            command,
            check=False,
            capture_output=True,
            text=True,
            timeout=5,
        )
    except Exception:
        return ""
    output = (completed.stdout or completed.stderr or "").strip()
    return output[:2000]


def collect_board_info() -> Dict[str, str]:
    info = {
        "hostname": socket.gethostname(),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "python": platform.python_version(),
        "cwd": os.getcwd(),
    }

    os_release = Path("/etc/os-release")
    if os_release.exists():
        info["os_release"] = os_release.read_text(encoding="utf-8", errors="ignore")[:1500].strip()

    if shutil.which("uname"):
        info["uname"] = _safe_run(["uname", "-a"])
    if shutil.which("uptime"):
        info["uptime"] = _safe_run(["uptime"])
    if shutil.which("ip"):
        info["ip_addr"] = _safe_run(["ip", "-brief", "addr"])

    return info


def append_board_info_to_system_prompt(prompt: str, config: Dict) -> str:
    if not config.get("app", {}).get("append_board_info", True):
        return prompt

    info = collect_board_info()
    lines = [prompt.rstrip(), "", "Board runtime information:"]
    for key, value in info.items():
        if value:
            lines.append(f"- {key}: {value}")
    return "\n".join(lines).strip()
