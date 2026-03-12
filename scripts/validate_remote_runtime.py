# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 autoexecra contributors
# Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import argparse
import json
import posixpath
import shlex
from typing import Any

import paramiko


def ensure_remote_dir(sftp: paramiko.SFTPClient, remote_dir: str) -> None:
    current = ""
    for part in remote_dir.strip("/").split("/"):
        current = f"{current}/{part}"
        try:
            sftp.stat(current)
        except OSError:
            sftp.mkdir(current)


def read_remote_text(sftp: paramiko.SFTPClient, path: str) -> str:
    with sftp.file(path, "r") as handle:
        return handle.read().decode("utf-8")


def write_remote_text(sftp: paramiko.SFTPClient, path: str, content: str) -> None:
    ensure_remote_dir(sftp, posixpath.dirname(path))
    with sftp.file(path, "w") as handle:
        handle.write(content.encode("utf-8"))


def run_command(
    client: paramiko.SSHClient,
    command: str,
    *,
    check: bool = True,
    sudo: bool = False,
    password: str = "",
) -> tuple[int, str]:
    if sudo:
        quoted = shlex.quote(command)
        if password:
            command = f"printf '%s\\n' {shlex.quote(password)} | sudo -S -p '' sh -lc {quoted}"
        else:
            command = f"sudo sh -lc {quoted}"
    stdin, stdout, stderr = client.exec_command(command, get_pty=True)
    del stdin
    output = stdout.read().decode("utf-8", errors="replace") + stderr.read().decode("utf-8", errors="replace")
    status = stdout.channel.recv_exit_status()
    print(f"COMMAND {command}\n{output}")
    if check and status != 0:
        raise RuntimeError(f"Command failed with exit code {status}: {command}\n{output}")
    return status, output


def build_runtime_config(template_text: str) -> str:
    config = json.loads(template_text)
    config.setdefault("gateway", {})["host"] = "0.0.0.0"
    config.setdefault("gateway", {})["port"] = 8080
    config.setdefault("app", {})["name"] = "autoexecra"
    for level in config.get("ai", {}).values():
        if not isinstance(level, dict):
            continue
        level.pop("api_key_env", None)
        level["api_key"] = "${AUTOEXECRA_API_KEY}"
    return json.dumps(config, ensure_ascii=False, indent=2)


def build_env_file(remote_dir: str, python_bin: str, api_key: str, model_level: int, port: int) -> str:
    lines = [
        f"AUTOEXECRA_PYTHON={python_bin}",
        f"AUTOEXECRA_CONFIG={posixpath.join(remote_dir, 'config.json')}",
        f"AUTOEXECRA_MODEL_LEVEL={model_level}",
        "AUTOEXECRA_HOST=0.0.0.0",
        f"AUTOEXECRA_PORT={port}",
    ]
    if api_key:
        lines.append(f"AUTOEXECRA_API_KEY={api_key}")
    return "\n".join(lines) + "\n"


def build_service(template_text: str, remote_dir: str, user: str, group: str) -> str:
    replacements = {
        "User=root": f"User={user}",
        "Group=root": f"Group={group}",
        "WorkingDirectory=/opt/autoexecra": f"WorkingDirectory={remote_dir}",
        "EnvironmentFile=/opt/autoexecra/deploy/autoexecra.env": (
            f"EnvironmentFile={posixpath.join(remote_dir, 'deploy/autoexecra.env')}"
        ),
    }
    result = template_text
    for old, new in replacements.items():
        result = result.replace(old, new)
    return result


def build_http_probe(remote_python: str, port: int) -> str:
    return f"""{remote_python} - <<'PY'
import json
import time
import urllib.request

base = \"http://127.0.0.1:{port}\"

def call(path, method=\"GET\", payload=None):
    headers = {{}}
    data = None
    if payload is not None:
        headers[\"Content-Type\"] = \"application/json\"
        data = json.dumps(payload).encode(\"utf-8\")
    request = urllib.request.Request(base + path, data=data, method=method, headers=headers)
    with urllib.request.urlopen(request, timeout=60) as response:
        body = response.read().decode(\"utf-8\")
        return response.status, body

last_error = None
for _ in range(30):
    try:
        health_status, health_body = call(\"/healthz\")
        break
    except Exception as exc:
        last_error = repr(exc)
        time.sleep(1)
else:
    raise SystemExit(f\"healthz not reachable: {{last_error}}\")

status_status, status_body = call(\"/api/status\")
inject_status, inject_body = call(
    \"/api/chat.inject\",
    method=\"POST\",
    payload={{\"session_id\": \"api-demo\", \"content\": \"remote inject\"}},
)
agent_status, agent_body = call(
    \"/api/agent\",
    method=\"POST\",
    payload={{\"session_id\": \"api-demo\", \"message\": \"请读取 /etc/os-release 并总结系统版本\"}},
)
session_status, session_body = call(\"/api/sessions/api-demo\")
webhook_status, webhook_body = call(
    \"/api/webhook/webhook-demo\",
    method=\"POST\",
    payload={{\"message\": \"Webhook received.\", \"auto_reply\": True}},
)
index_status, index_body = call(\"/\")

summary = {{
    \"healthz\": {{\"status\": health_status, \"body\": json.loads(health_body)}},
    \"status\": {{\"status\": status_status, \"body\": json.loads(status_body)}},
    \"chat_inject\": {{\"status\": inject_status, \"body\": json.loads(inject_body)}},
    \"agent\": {{\"status\": agent_status, \"body\": json.loads(agent_body)}},
    \"session\": {{\"status\": session_status, \"body\": json.loads(session_body)}},
    \"webhook\": {{\"status\": webhook_status, \"body\": json.loads(webhook_body)}},
    \"index\": {{\"status\": index_status, \"length\": len(index_body), \"has_brand\": \"autoexecra\" in index_body}},
}}
print(json.dumps(summary, ensure_ascii=False, indent=2))
PY"""


def main() -> int:
    parser = argparse.ArgumentParser(description="Install service configuration and validate a remote autoexecra runtime")
    parser.add_argument("--host", required=True)
    parser.add_argument("--user", required=True)
    parser.add_argument("--password", default="")
    parser.add_argument("--port", type=int, default=22)
    parser.add_argument("--remote-dir", required=True)
    parser.add_argument("--remote-python", required=True)
    parser.add_argument("--service-user", default="")
    parser.add_argument("--service-group", default="")
    parser.add_argument("--service-name", default="autoexecra-gateway.service")
    parser.add_argument("--api-key", default="")
    parser.add_argument("--model-level", type=int, default=1)
    parser.add_argument("--gateway-port", type=int, default=8080)
    args = parser.parse_args()

    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    use_key_auth = not bool(args.password)
    client.connect(
        hostname=args.host,
        port=args.port,
        username=args.user,
        password=args.password or None,
        look_for_keys=use_key_auth,
        allow_agent=use_key_auth,
        timeout=20,
    )

    sftp = client.open_sftp()
    try:
        remote_dir = args.remote_dir.rstrip("/")
        service_user = args.service_user or args.user
        service_group = args.service_group or service_user
        service_path = f"/etc/systemd/system/{args.service_name}"

        config_template = read_remote_text(sftp, posixpath.join(remote_dir, "config.example.json"))
        service_template = read_remote_text(sftp, posixpath.join(remote_dir, "deploy/systemd/autoexecra-gateway.service"))

        write_remote_text(sftp, posixpath.join(remote_dir, "config.json"), build_runtime_config(config_template))
        write_remote_text(
            sftp,
            posixpath.join(remote_dir, "deploy/autoexecra.env"),
            build_env_file(remote_dir, args.remote_python, args.api_key, args.model_level, args.gateway_port),
        )
        write_remote_text(
            sftp,
            posixpath.join(remote_dir, "deploy/systemd/autoexecra-gateway.runtime.service"),
            build_service(service_template, remote_dir, service_user, service_group),
        )

        env_prefix = f"export AUTOEXECRA_API_KEY={shlex.quote(args.api_key)}; " if args.api_key else ""
        run_command(
            client,
            f"cd {shlex.quote(remote_dir)} && {env_prefix}{args.remote_python} -m autoexecra --config config.json --model-level {args.model_level} doctor",
        )
        run_command(
            client,
            f"cd {shlex.quote(remote_dir)} && {env_prefix}{args.remote_python} -m autoexecra --config config.json --model-level {args.model_level} oneshot --prompt {shlex.quote('请读取 /etc/os-release 并总结当前系统版本，再补充 uname -a 的内核信息')}",
        )

        run_command(
            client,
            "systemctl disable --now autoexecra-gateway.service || true; "
            "pkill -f '/autoexecra/.venv/bin/python -m autoexecra' || true; "
            "pkill -f 'python3 -m autoexecra' || true; "
            "pkill -f '/autoexecra/config' || true",
            check=False,
            sudo=args.user != "root",
            password=args.password,
        )

        run_command(
            client,
            f"cp {shlex.quote(posixpath.join(remote_dir, 'deploy/systemd/autoexecra-gateway.runtime.service'))} {shlex.quote(service_path)}",
            sudo=args.user != "root",
            password=args.password,
        )
        run_command(client, "systemctl daemon-reload", sudo=args.user != "root", password=args.password)
        run_command(client, f"systemctl enable {shlex.quote(args.service_name)}", sudo=args.user != "root", password=args.password)
        run_command(client, f"systemctl restart {shlex.quote(args.service_name)}", sudo=args.user != "root", password=args.password)
        run_command(client, f"systemctl is-active {shlex.quote(args.service_name)}", sudo=args.user != "root", password=args.password)
        run_command(client, f"systemctl status {shlex.quote(args.service_name)} --no-pager | head -n 20", sudo=args.user != "root", password=args.password)

        run_command(
            client,
            "if command -v ufw >/dev/null 2>&1; then ufw allow 8080/tcp || true; fi; "
            "if command -v firewall-cmd >/dev/null 2>&1; then firewall-cmd --permanent --add-port=8080/tcp || true; firewall-cmd --reload || true; fi",
            check=False,
            sudo=args.user != "root",
            password=args.password,
        )
        run_command(client, f"cd {shlex.quote(remote_dir)} && {build_http_probe(args.remote_python, args.gateway_port)}")
        return 0
    finally:
        sftp.close()
        client.close()


if __name__ == "__main__":
    raise SystemExit(main())