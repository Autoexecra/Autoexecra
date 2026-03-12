# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 autoexecra contributors
# Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import argparse
import os
import posixpath
import shlex
import subprocess
import tempfile
from pathlib import Path
from typing import Iterable

import paramiko


DEFAULT_EXCLUDED_DIRS = {
    ".git",
    ".venv",
    ".vscode",
    ".pytest_cache",
    ".mypy_cache",
    ".deps",
    ".tmp-gateway",
    ".dist",
    "__pycache__",
    "autoexecra.egg-info",
    "autoexecra-main",
}
DEFAULT_EXCLUDED_FILES = {".DS_Store"}
DEFAULT_EXCLUDED_SUFFIXES = {".pyc", ".pyo"}
TEXT_UPLOAD_SUFFIXES = {
    ".env",
    ".example",
    ".json",
    ".md",
    ".py",
    ".service",
    ".sh",
    ".txt",
    ".toml",
    ".yml",
    ".yaml",
}
TEXT_UPLOAD_NAMES = {".gitignore", "提示词"}


def merge_exclusions(defaults: set[str], extras: Iterable[str] | None) -> set[str]:
    merged = set(defaults)
    if extras:
        merged.update(item for item in extras if item)
    return merged


def iter_files(
    root: Path,
    excluded_dirs: set[str] | None = None,
    excluded_files: set[str] | None = None,
    excluded_suffixes: set[str] | None = None,
):
    excluded_dirs = excluded_dirs or DEFAULT_EXCLUDED_DIRS
    excluded_files = excluded_files or DEFAULT_EXCLUDED_FILES
    excluded_suffixes = excluded_suffixes or DEFAULT_EXCLUDED_SUFFIXES
    for path in root.rglob("*"):
        relative = path.relative_to(root)
        if any(part in excluded_dirs for part in relative.parts):
            continue
        if path.is_dir():
            continue
        if path.name in excluded_files or path.suffix in excluded_suffixes:
            continue
        yield path, relative.as_posix()


def should_normalize_text(path: Path, payload: bytes) -> bool:
    if b"\x00" in payload:
        return False
    if path.name in TEXT_UPLOAD_NAMES or path.suffix.lower() in TEXT_UPLOAD_SUFFIXES:
        return True
    try:
        payload.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


def upload_file(sftp: paramiko.SFTPClient, local_path: Path, remote_path: str) -> None:
    payload = local_path.read_bytes()
    if should_normalize_text(local_path, payload):
        payload = payload.replace(b"\r\n", b"\n")
        temp_path = ""
        try:
            with tempfile.NamedTemporaryFile(delete=False) as handle:
                handle.write(payload)
                temp_path = handle.name
            sftp.put(temp_path, remote_path)
        finally:
            if temp_path:
                try:
                    os.unlink(temp_path)
                except OSError:
                    pass
        return
    sftp.put(str(local_path), remote_path)


def upload_single_file(client: paramiko.SSHClient, local_path: Path, remote_path: str) -> None:
    sftp = client.open_sftp()
    try:
        ensure_remote_dir(sftp, posixpath.dirname(remote_path))
        upload_file(sftp, local_path, remote_path)
        print(f"UPLOAD {local_path.name}")
    finally:
        sftp.close()


def ensure_remote_dir(sftp: paramiko.SFTPClient, remote_dir: str) -> None:
    current = ""
    for part in remote_dir.strip("/").split("/"):
        current = f"{current}/{part}"
        try:
            sftp.stat(current)
        except OSError:
            sftp.mkdir(current)


def upload_tree(
    client: paramiko.SSHClient,
    local_root: Path,
    remote_root: str,
    excluded_dirs: set[str],
    excluded_files: set[str],
    excluded_suffixes: set[str],
) -> None:
    sftp = client.open_sftp()
    try:
        ensure_remote_dir(sftp, remote_root)
        for local_path, relative in iter_files(local_root, excluded_dirs, excluded_files, excluded_suffixes):
            remote_path = posixpath.join(remote_root, relative)
            ensure_remote_dir(sftp, posixpath.dirname(remote_path))
            upload_file(sftp, local_path, remote_path)
            print(f"UPLOAD {relative}")
    finally:
        sftp.close()


def run_command(client: paramiko.SSHClient, command: str, check: bool = True) -> tuple[int, str]:
    stdin, stdout, stderr = client.exec_command(command, get_pty=True)
    del stdin
    output = stdout.read().decode("utf-8", errors="replace") + stderr.read().decode("utf-8", errors="replace")
    status = stdout.channel.recv_exit_status()
    print(f"COMMAND {command}\n{output}")
    if check and status != 0:
        raise RuntimeError(f"Command failed with exit code {status}: {command}\n{output}")
    return status, output


def shell_quote(value: str) -> str:
    return shlex.quote(value)


def wrap_privileged_command(command: str, args: argparse.Namespace) -> str:
    if getattr(args, "sudo", False):
        return f"sudo -n {command}"
    return command


def build_install_command(args: argparse.Namespace) -> str:
    remote_script = posixpath.join(args.remote_dir, "install.sh")
    pieces = [
        f"cd {shell_quote(args.remote_dir)}",
        "&&",
        "sh",
        shell_quote(remote_script),
        "--source-dir",
        shell_quote(args.remote_dir),
        "--install-dir",
        shell_quote(args.install_dir),
        "--config-dir",
        shell_quote(args.config_dir),
        "--service-name",
        shell_quote(args.service_name),
        "--python-cmd",
        shell_quote(args.python_cmd),
        "--model-level",
        str(args.model_level),
        "--host",
        shell_quote(args.gateway_host),
        "--port",
        str(args.gateway_port),
    ]
    if args.refresh_config:
        pieces.append("--refresh-config")
    if not args.start_service:
        pieces.append("--skip-start")
    return " ".join(pieces)


def build_smoke_test(args: argparse.Namespace) -> str:
    env_file = posixpath.join(args.install_dir, "deploy", "autoexecra.env")
    config_path = posixpath.join(args.config_dir, "config.json")
    return " ".join(
        [
            "/bin/sh -lc",
            shell_quote(
                "set -eu; "
                f"test -f {shell_quote(config_path)}; "
                f"test -f {shell_quote(env_file)}; "
                f"cd {shell_quote(args.install_dir)}; "
                f"systemctl is-active {shell_quote(args.service_name)}; "
                f". {shell_quote(env_file)}; "
                '"${AUTOEXECRA_PYTHON:-python3}" -m autoexecra '
                '--config "${AUTOEXECRA_CONFIG}" '
                '--model-level "${AUTOEXECRA_MODEL_LEVEL:-1}" '
                'doctor --skip-llm; '
                '"${AUTOEXECRA_PYTHON:-python3}" - <<\'PY\'\n'
                "import json\n"
                "import time\n"
                "import urllib.request\n"
                f"base = 'http://127.0.0.1:{args.gateway_port}'\n"
                "last_error = None\n"
                "for _ in range(30):\n"
                "    try:\n"
                "        with urllib.request.urlopen(base + '/healthz', timeout=10) as response:\n"
                "            health = json.loads(response.read().decode('utf-8'))\n"
                "        break\n"
                "    except Exception as exc:\n"
                "        last_error = repr(exc)\n"
                "        time.sleep(1)\n"
                "else:\n"
                "    raise SystemExit(f'healthz not reachable: {last_error}')\n"
                "with urllib.request.urlopen(base + '/api/status', timeout=10) as response:\n"
                "    status = json.loads(response.read().decode('utf-8'))\n"
                "print(json.dumps({'healthz': health, 'status': status}, ensure_ascii=False, indent=2))\n"
                "PY"
            ),
        ]
    )


def build_remote_rpm_install_command(args: argparse.Namespace, remote_rpm_path: str) -> str:
    return " ".join(
        [
            "/bin/sh -lc",
            shell_quote(
                "set -eu; "
                f"pkg={shell_quote(remote_rpm_path)}; "
                "if command -v dnf >/dev/null 2>&1; then "
                '  dnf install -y "$pkg"; '
                "elif command -v yum >/dev/null 2>&1; then "
                '  yum localinstall -y "$pkg" || yum install -y "$pkg"; '
                "elif command -v zypper >/dev/null 2>&1; then "
                '  zypper --non-interactive install "$pkg"; '
                "elif command -v rpm >/dev/null 2>&1; then "
                '  rpm -Uvh --replacepkgs "$pkg"; '
                "else "
                "  echo 'No RPM installer is available on the target host.' >&2; "
                "  exit 1; "
                "fi; "
                f"systemctl status {shell_quote(args.service_name)} --no-pager"
            ),
        ]
    )


def select_latest_rpm(output_dir: Path) -> Path:
    candidates = sorted(
        (path for path in output_dir.glob("*.rpm") if not path.name.endswith(".src.rpm")),
        key=lambda item: item.stat().st_mtime,
        reverse=True,
    )
    if not candidates:
        raise FileNotFoundError(f"No binary RPM found in {output_dir}")
    return candidates[0]


def build_rpm_package(args: argparse.Namespace, local_root: Path) -> Path:
    script_path = Path(args.rpm_build_script).expanduser()
    if not script_path.is_absolute():
        script_path = (local_root / script_path).resolve()
    if not script_path.is_file():
        raise FileNotFoundError(f"RPM build script not found: {script_path}")

    source_dir = Path(args.rpm_source_dir).expanduser() if args.rpm_source_dir else local_root
    if not source_dir.is_absolute():
        source_dir = (local_root / source_dir).resolve()
    output_dir = Path(args.rpm_output_dir).expanduser() if args.rpm_output_dir else (local_root / ".dist" / "rpms")
    if not output_dir.is_absolute():
        output_dir = (local_root / output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    command = [
        "sh",
        str(script_path),
        "--source-dir",
        str(source_dir),
        "--output-dir",
        str(output_dir),
        "--install-dir",
        args.install_dir,
        "--config-dir",
        args.config_dir,
        "--service-name",
        args.service_name,
    ]
    print(f"COMMAND {' '.join(shell_quote(part) for part in command)}")
    result = subprocess.run(command, cwd=str(local_root), capture_output=True, text=True, check=False)
    if result.stdout:
        print(result.stdout, end="" if result.stdout.endswith("\n") else "\n")
    if result.stderr:
        print(result.stderr, end="" if result.stderr.endswith("\n") else "\n")
    if result.returncode != 0:
        raise RuntimeError(f"RPM build failed with exit code {result.returncode}")
    return select_latest_rpm(output_dir)


def lookup_ssh_config(host: str) -> dict[str, object]:
    config_path = Path.home() / ".ssh" / "config"
    if not config_path.is_file():
        return {}

    ssh_config = paramiko.SSHConfig()
    with config_path.open("r", encoding="utf-8") as handle:
        ssh_config.parse(handle)

    resolved = ssh_config.lookup(host)
    options: dict[str, object] = {}
    if resolved.get("hostname"):
        options["hostname"] = resolved["hostname"]
    if resolved.get("port"):
        try:
            options["port"] = int(resolved["port"])
        except ValueError:
            pass
    if resolved.get("user"):
        options["user"] = resolved["user"]
    if resolved.get("proxycommand"):
        options["proxycommand"] = resolved["proxycommand"]
    identity_files = resolved.get("identityfile") or []
    if identity_files:
        options["identityfile"] = [os.path.expanduser(path) for path in identity_files]
    return options


def connect_ssh(client: paramiko.SSHClient, args: argparse.Namespace) -> None:
    ssh_config = lookup_ssh_config(args.host)
    hostname = str(ssh_config.get("hostname", args.host))
    port = int(ssh_config.get("port", args.port))
    username = str(ssh_config.get("user", args.user))
    proxycommand = ssh_config.get("proxycommand")
    key_filenames = ssh_config.get("identityfile")

    def build_kwargs(password: str | None, *, look_for_keys: bool, allow_agent: bool) -> dict[str, object]:
        kwargs: dict[str, object] = {
            "hostname": hostname,
            "port": port,
            "username": username,
            "password": password,
            "look_for_keys": look_for_keys,
            "allow_agent": allow_agent,
            "timeout": 20,
        }
        if key_filenames:
            kwargs["key_filename"] = key_filenames
        if proxycommand:
            kwargs["sock"] = paramiko.ProxyCommand(str(proxycommand))
        return kwargs

    if args.password:
        client.connect(**build_kwargs(args.password, look_for_keys=args.use_keys, allow_agent=args.use_keys))
        return

    attempts = [
        {"look_for_keys": True, "allow_agent": True, "password": None},
        {"look_for_keys": False, "allow_agent": False, "password": ""},
    ]
    last_error: Exception | None = None
    for attempt in attempts:
        try:
            client.connect(
                **build_kwargs(
                    attempt["password"],
                    look_for_keys=attempt["look_for_keys"],
                    allow_agent=attempt["allow_agent"],
                )
            )
            return
        except Exception as exc:  # pragma: no cover - network dependent
            last_error = exc
    if last_error is not None:
        raise last_error


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Copy the local source tree to a remote host, run install.sh, and verify the service"
    )
    parser.add_argument("--host", required=True, help="Remote SSH host")
    parser.add_argument("--user", required=True, help="Remote SSH user")
    parser.add_argument("--password", default="", help="Remote SSH password; empty means key or empty-password login")
    parser.add_argument("--port", type=int, default=22, help="Remote SSH port")
    parser.add_argument("--remote-dir", default="/opt/autoexecra", help="Remote source upload directory")
    parser.add_argument(
        "--deployment-mode",
        choices=("source", "rpm"),
        default="source",
        help="Deployment flow: upload source tree or build and install an RPM package",
    )
    parser.add_argument(
        "--remote-package-dir",
        default="/tmp/autoexecra-rpms",
        help="Remote directory used to upload built RPM packages",
    )
    parser.add_argument(
        "--rpm-build-script",
        default="scripts/build_rpm.sh",
        help="Local RPM build script path",
    )
    parser.add_argument(
        "--rpm-source-dir",
        default="",
        help="Local source directory passed to the RPM build script; defaults to the current repository",
    )
    parser.add_argument(
        "--rpm-output-dir",
        default="",
        help="Local directory for built RPM packages; defaults to .dist/rpms under the repository root",
    )
    parser.add_argument("--install-dir", default="/opt/autoexecra", help="Remote runtime directory")
    parser.add_argument("--config-dir", default="/etc/autoexecra", help="Remote configuration directory")
    parser.add_argument("--service-name", default="autoexecra-gateway.service", help="systemd service name")
    parser.add_argument("--clean", action="store_true", help="Remove the remote source directory before upload")
    parser.add_argument("--python-cmd", default="python3", help="Remote Python executable")
    parser.add_argument("--model-level", type=int, default=1, help="Default model level written to the runtime env file")
    parser.add_argument("--gateway-host", default="0.0.0.0", help="Gateway host written to the runtime env file")
    parser.add_argument("--gateway-port", type=int, default=8080, help="Gateway port written to the runtime env file")
    parser.add_argument("--use-keys", action="store_true", help="Allow SSH key and agent authentication when a password is provided")
    parser.add_argument("--sudo", action="store_true", help="Run remote install and validation commands with sudo -n")
    parser.add_argument(
        "--exclude-dir",
        action="append",
        default=[],
        help="Directory name to exclude during upload; may be specified multiple times",
    )
    parser.add_argument(
        "--exclude-file",
        action="append",
        default=[],
        help="File name to exclude during upload; may be specified multiple times",
    )
    parser.add_argument(
        "--exclude-suffix",
        action="append",
        default=[],
        help="File suffix to exclude during upload; may be specified multiple times",
    )
    parser.add_argument(
        "--refresh-config",
        action="store_true",
        help="Overwrite the remote config file from the uploaded source tree if config.json exists there",
    )
    parser.set_defaults(install=True, test=True, start_service=True)
    parser.add_argument("--install", dest="install", action="store_true", help="Run remote install.sh after upload (default)")
    parser.add_argument("--skip-install", dest="install", action="store_false", help="Upload source only")
    parser.add_argument("--test", dest="test", action="store_true", help="Run the smoke test after deployment (default)")
    parser.add_argument("--skip-test", dest="test", action="store_false", help="Skip the smoke test")
    parser.add_argument(
        "--start-service",
        dest="start_service",
        action="store_true",
        help="Start or restart the systemd service from install.sh (default)",
    )
    parser.add_argument(
        "--skip-start-service",
        dest="start_service",
        action="store_false",
        help="Prepare files only; do not start or restart the service",
    )
    args = parser.parse_args(argv)

    local_root = Path(__file__).resolve().parent
    excluded_dirs = merge_exclusions(DEFAULT_EXCLUDED_DIRS, args.exclude_dir)
    excluded_files = merge_exclusions(DEFAULT_EXCLUDED_FILES, args.exclude_file)
    excluded_suffixes = merge_exclusions(DEFAULT_EXCLUDED_SUFFIXES, args.exclude_suffix)

    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    connect_ssh(client, args)
    try:
        if args.deployment_mode == "source":
            if args.clean:
                run_command(
                    client,
                    wrap_privileged_command(
                        f"rm -rf {shell_quote(args.remote_dir)} && mkdir -p {shell_quote(args.remote_dir)}",
                        args,
                    ),
                )
            else:
                run_command(client, wrap_privileged_command(f"mkdir -p {shell_quote(args.remote_dir)}", args))

            upload_tree(client, local_root, args.remote_dir, excluded_dirs, excluded_files, excluded_suffixes)

            if args.install:
                run_command(client, wrap_privileged_command(build_install_command(args), args))
        else:
            rpm_path = build_rpm_package(args, local_root)
            if args.clean:
                run_command(client, f"rm -rf {shell_quote(args.remote_package_dir)} && mkdir -p {shell_quote(args.remote_package_dir)}")
            else:
                run_command(client, f"mkdir -p {shell_quote(args.remote_package_dir)}")

            remote_rpm_path = posixpath.join(args.remote_package_dir, rpm_path.name)
            upload_single_file(client, rpm_path, remote_rpm_path)

            if args.install:
                run_command(client, wrap_privileged_command(build_remote_rpm_install_command(args, remote_rpm_path), args))

        if args.test:
            run_command(client, wrap_privileged_command(build_smoke_test(args), args))

        return 0
    finally:
        client.close()


if __name__ == "__main__":
    raise SystemExit(main())