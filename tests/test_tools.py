# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 autoexecra contributors
# Licensed under the Apache License, Version 2.0.

import json
import tempfile
import unittest
from pathlib import Path

from autoexecra.tools import ToolExecutor


class ToolExecutorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.config = {
            "app": {
                "workspace_root": self.temp_dir.name,
                "command_timeout_seconds": 5,
                "max_output_chars": 4000,
            }
        }
        self.executor = ToolExecutor(self.config)

    def test_write_and_read_file(self) -> None:
        write_result = self.executor.execute("write_file", {"path": "demo.txt", "content": "line1\nline2\n"})
        self.assertTrue(write_result["ok"])
        read_result = self.executor.execute("read_file", {"path": "demo.txt", "start_line": 2, "end_line": 2})
        self.assertEqual(read_result["content"], "line2")

    def test_list_directory(self) -> None:
        Path(self.temp_dir.name, "one.txt").write_text("1", encoding="utf-8")
        result = self.executor.execute("list_directory", {"path": "."})
        names = [entry["name"] for entry in result["entries"]]
        self.assertIn("one.txt", names)

    def test_run_shell_command(self) -> None:
        result = self.executor.execute("run_shell_command", {"command": "python --version"})
        self.assertIn("returncode", result)

    def test_search_text(self) -> None:
        sample_path = Path(self.temp_dir.name) / "sample.txt"
        sample_path.write_text("alpha\nbeta\nalpha\n", encoding="utf-8")
        result = self.executor.execute("search_text", {"path": ".", "pattern": "alpha"})
        self.assertEqual(len(result["matches"]), 2)

    def test_execute_for_cli_returns_json(self) -> None:
        payload = self.executor.execute_for_cli("get_system_status", {})
        self.assertIsInstance(json.loads(payload), dict)


if __name__ == "__main__":
    unittest.main()
