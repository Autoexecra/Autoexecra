# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 autoexecra contributors
# Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Dict, List

from autoexecra.board_info import collect_board_info


def _truncate(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + "\n...<truncated>"


class ToolExecutor:
    def __init__(self, config: Dict[str, Any]):
        app_config = config.get("app", {})
        self.config = config
        self.workspace_root = Path(app_config.get("workspace_root", ".")).resolve()
        self.default_timeout = int(app_config.get("command_timeout_seconds", 20))
        self.max_output_chars = int(app_config.get("max_output_chars", 12000))

    def tool_definitions(self) -> List[Dict[str, Any]]:
        return [
            {
                "type": "function",
                "function": {
                    "name": "run_shell_command",
                    "description": "Run a shell command on the local embedded Linux system.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "command": {"type": "string"},
                            "timeout_seconds": {"type": "integer", "minimum": 1, "maximum": 120},
                            "cwd": {"type": "string"},
                        },
                        "required": ["command"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "list_directory",
                    "description": "List files and directories.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "path": {"type": "string"},
                            "max_entries": {"type": "integer", "minimum": 1, "maximum": 500},
                        },
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "read_file",
                    "description": "Read a text file with optional line bounds.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "path": {"type": "string"},
                            "start_line": {"type": "integer", "minimum": 1},
                            "end_line": {"type": "integer", "minimum": 1},
                        },
                        "required": ["path"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "write_file",
                    "description": "Write or append text to a file.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "path": {"type": "string"},
                            "content": {"type": "string"},
                            "append": {"type": "boolean"},
                        },
                        "required": ["path", "content"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "search_text",
                    "description": "Search for a regex pattern inside files under a path.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "path": {"type": "string"},
                            "pattern": {"type": "string"},
                            "max_matches": {"type": "integer", "minimum": 1, "maximum": 200},
                        },
                        "required": ["pattern"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "get_system_status",
                    "description": "Get summarized board runtime status.",
                    "parameters": {"type": "object", "properties": {}},
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "get_process_table",
                    "description": "List the top processes by CPU usage.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "limit": {"type": "integer", "minimum": 1, "maximum": 50}
                        },
                    },
                },
            },
        ]

    def execute(self, name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        method = getattr(self, f"tool_{name}", None)
        if method is None:
            return {"ok": False, "error": f"Unknown tool: {name}"}
        try:
            return method(arguments or {})
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def _resolve_path(self, raw_path: str | None) -> Path:
        if not raw_path:
            return self.workspace_root
        candidate = Path(raw_path)
        if candidate.is_absolute():
            return candidate
        return (self.workspace_root / candidate).resolve()

    def tool_run_shell_command(self, arguments: Dict[str, Any]) -> Dict[str, Any]:
        command = arguments["command"]
        timeout = int(arguments.get("timeout_seconds", self.default_timeout))
        cwd = str(self._resolve_path(arguments.get("cwd")))
        started = time.time()
        completed = subprocess.run(
            command,
            shell=True,
            cwd=cwd,
            text=True,
            capture_output=True,
            timeout=timeout,
        )
        output = "\n".join([part for part in [completed.stdout, completed.stderr] if part])
        return {
            "ok": completed.returncode == 0,
            "returncode": completed.returncode,
            "cwd": cwd,
            "duration_seconds": round(time.time() - started, 3),
            "output": _truncate(output.strip(), self.max_output_chars),
        }

    def tool_list_directory(self, arguments: Dict[str, Any]) -> Dict[str, Any]:
        path = self._resolve_path(arguments.get("path"))
        max_entries = int(arguments.get("max_entries", 200))
        entries = []
        for item in sorted(path.iterdir(), key=lambda value: value.name)[:max_entries]:
            entries.append(
                {
                    "name": item.name,
                    "path": str(item),
                    "type": "dir" if item.is_dir() else "file",
                    "size": item.stat().st_size if item.is_file() else None,
                }
            )
        return {"ok": True, "path": str(path), "entries": entries}

    def tool_read_file(self, arguments: Dict[str, Any]) -> Dict[str, Any]:
        path = self._resolve_path(arguments["path"])
        start_line = int(arguments.get("start_line", 1))
        end_line = int(arguments.get("end_line", start_line + 199))
        lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
        slice_lines = lines[start_line - 1 : end_line]
        content = "\n".join(slice_lines)
        return {
            "ok": True,
            "path": str(path),
            "start_line": start_line,
            "end_line": min(end_line, len(lines)),
            "content": _truncate(content, self.max_output_chars),
        }

    def tool_write_file(self, arguments: Dict[str, Any]) -> Dict[str, Any]:
        path = self._resolve_path(arguments["path"])
        append = bool(arguments.get("append", False))
        path.parent.mkdir(parents=True, exist_ok=True)
        mode = "a" if append else "w"
        with path.open(mode, encoding="utf-8") as handle:
            handle.write(arguments["content"])
        return {"ok": True, "path": str(path), "bytes_written": len(arguments["content"])}

    def tool_search_text(self, arguments: Dict[str, Any]) -> Dict[str, Any]:
        root = self._resolve_path(arguments.get("path"))
        pattern = re.compile(arguments["pattern"])
        max_matches = int(arguments.get("max_matches", 50))
        matches = []
        for path in root.rglob("*"):
            if not path.is_file():
                continue
            try:
                lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
            except OSError:
                continue
            for index, line in enumerate(lines, start=1):
                if pattern.search(line):
                    matches.append({"path": str(path), "line": index, "text": line[:300]})
                    if len(matches) >= max_matches:
                        return {"ok": True, "path": str(root), "matches": matches}
        return {"ok": True, "path": str(root), "matches": matches}

    def tool_get_system_status(self, arguments: Dict[str, Any]) -> Dict[str, Any]:
        info = collect_board_info()
        loadavg = ""
        meminfo = ""
        if Path("/proc/loadavg").exists():
            loadavg = Path("/proc/loadavg").read_text(encoding="utf-8", errors="ignore").strip()
        if Path("/proc/meminfo").exists():
            meminfo = _truncate(Path("/proc/meminfo").read_text(encoding="utf-8", errors="ignore"), 1200)
        disk = shutil.disk_usage(self.workspace_root)
        return {
            "ok": True,
            "board_info": info,
            "loadavg": loadavg,
            "meminfo": meminfo,
            "workspace_root": str(self.workspace_root),
            "disk": {
                "total": disk.total,
                "used": disk.used,
                "free": disk.free,
            },
        }

    def tool_get_process_table(self, arguments: Dict[str, Any]) -> Dict[str, Any]:
        limit = int(arguments.get("limit", 10))
        completed = subprocess.run(
            f"ps -eo pid,ppid,comm,%cpu,%mem --sort=-%cpu | head -n {limit + 1}",
            shell=True,
            text=True,
            capture_output=True,
            timeout=min(self.default_timeout, 10),
        )
        output = completed.stdout or completed.stderr
        return {
            "ok": completed.returncode == 0,
            "output": _truncate(output.strip(), self.max_output_chars),
        }

    def execute_for_cli(self, name: str, arguments: Dict[str, Any]) -> str:
        return json.dumps(self.execute(name, arguments), ensure_ascii=False, indent=2)
