# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 autoexecra contributors
# Licensed under the Apache License, Version 2.0.

import argparse
import tempfile
import unittest
from pathlib import Path

import deploy


class DeployScriptTests(unittest.TestCase):
    def test_iter_files_skips_local_only_paths(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            (root / "keep.txt").write_text("ok", encoding="utf-8")
            (root / ".git").mkdir()
            (root / ".git" / "config").write_text("x", encoding="utf-8")
            (root / ".venv").mkdir()
            (root / ".venv" / "pyvenv.cfg").write_text("x", encoding="utf-8")
            (root / ".vscode").mkdir()
            (root / ".vscode" / "settings.json").write_text("{}", encoding="utf-8")
            (root / "autoexecra-main").mkdir()
            (root / "autoexecra-main" / "README.md").write_text("x", encoding="utf-8")
            (root / "module.pyc").write_bytes(b"x")

            files = sorted(relative for _, relative in deploy.iter_files(root))

            self.assertEqual(files, ["keep.txt"])

    def test_build_install_command_includes_runtime_flags(self) -> None:
        args = argparse.Namespace(
            remote_dir="/opt/autoexecra",
            install_dir="/srv/autoexecra",
            config_dir="/etc/autoexecra",
            service_name="autoexecra-gateway.service",
            python_cmd="python3",
            model_level=2,
            gateway_host="0.0.0.0",
            gateway_port=9090,
            refresh_config=True,
            start_service=False,
        )

        command = deploy.build_install_command(args)

        self.assertIn("sh /opt/autoexecra/install.sh", command)
        self.assertIn("--source-dir /opt/autoexecra", command)
        self.assertIn("--install-dir /srv/autoexecra", command)
        self.assertIn("--config-dir /etc/autoexecra", command)
        self.assertIn("--refresh-config", command)
        self.assertIn("--skip-start", command)

    def test_build_remote_rpm_install_command_checks_service(self) -> None:
        args = argparse.Namespace(service_name="autoexecra-gateway.service")

        command = deploy.build_remote_rpm_install_command(args, "/tmp/autoexecra.rpm")

        self.assertIn("rpm -Uvh --replacepkgs \"$pkg\"", command)
        self.assertIn("systemctl status autoexecra-gateway.service --no-pager", command)

    def test_select_latest_rpm_prefers_newest_binary_package(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            older = root / "autoexecra-0.1.0-1.noarch.rpm"
            newer = root / "autoexecra-0.1.0-2.noarch.rpm"
            source = root / "autoexecra-0.1.0-2.src.rpm"
            older.write_bytes(b"older")
            newer.write_bytes(b"newer")
            source.write_bytes(b"source")
            older.touch()
            newer.touch()

            selected = deploy.select_latest_rpm(root)

            self.assertEqual(selected, newer)


if __name__ == "__main__":
    unittest.main()