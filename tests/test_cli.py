# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 autoexecra contributors
# Licensed under the Apache License, Version 2.0.

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from autoexecra.cli import main


class CliTests(unittest.TestCase):
    def _write_config(self, temp_dir: str) -> Path:
        config_path = Path(temp_dir) / "config.json"
        config_path.write_text(
            """
            {
              "app": {
                "workspace_root": "."
              },
              "ai": {
                "level1": {
                  "model": "demo",
                  "base_url": "https://example.com/v1",
                  "temperature": 0.1,
                  "max_tokens": 1024
                }
              }
            }
            """,
            encoding="utf-8",
        )
        return config_path

    def test_tool_command_does_not_require_api_key(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = self._write_config(temp_dir)

            buffer = io.StringIO()
            with redirect_stdout(buffer):
                exit_code = main([
                    "--config",
                    str(config_path),
                    "tool",
                    "get_system_status",
                ])

            self.assertEqual(exit_code, 0)
            self.assertIn('"ok": true', buffer.getvalue().lower())

    def test_doctor_skip_llm_does_not_require_api_key(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = self._write_config(temp_dir)

            buffer = io.StringIO()
            with redirect_stdout(buffer):
                exit_code = main([
                    "--config",
                    str(config_path),
                    "doctor",
                    "--skip-llm",
                ])

            self.assertEqual(exit_code, 0)
            self.assertIn('"skipped": true', buffer.getvalue().lower())

    def test_gateway_command_does_not_require_api_key(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = self._write_config(temp_dir)

            with patch("autoexecra.cli.run_gateway") as mocked_run_gateway:
                exit_code = main([
                    "--config",
                    str(config_path),
                    "gateway",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    "0",
                ])

            self.assertEqual(exit_code, 0)
            mocked_run_gateway.assert_called_once()

    def test_tool_command_accepts_args_file(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = self._write_config(temp_dir)
            args_path = Path(temp_dir) / "args.json"
            sample_path = Path(temp_dir) / "sample.txt"
            sample_path.write_text("alpha\nbeta\n", encoding="utf-8")
            args_path.write_text(
                json.dumps({"path": str(sample_path), "start_line": 2, "end_line": 2}),
                encoding="utf-8",
            )

            buffer = io.StringIO()
            with redirect_stdout(buffer):
                exit_code = main([
                    "--config",
                    str(config_path),
                    "tool",
                    "read_file",
                    "--args-file",
                    str(args_path),
                ])

            self.assertEqual(exit_code, 0)
            self.assertIn('"content": "beta"', buffer.getvalue().lower())


if __name__ == "__main__":
    unittest.main()