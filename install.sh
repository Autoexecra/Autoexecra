#!/bin/sh
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 autoexecra contributors
# Licensed under the Apache License, Version 2.0.

set -eu

SOURCE_DIR=""
INSTALL_DIR="/opt/autoexecra"
CONFIG_DIR="/etc/autoexecra"
SERVICE_NAME="autoexecra-gateway.service"
PYTHON_CMD="${AUTOEXECRA_PYTHON:-python3}"
MODEL_LEVEL="${AUTOEXECRA_MODEL_LEVEL:-1}"
GATEWAY_HOST="${AUTOEXECRA_HOST:-0.0.0.0}"
GATEWAY_PORT="${AUTOEXECRA_PORT:-8080}"
REFRESH_CONFIG=0
START_SERVICE=1

log() {
  printf '%s\n' "[autoexecra-install] $*" >&2
}

fail() {
  printf '%s\n' "[autoexecra-install] ERROR: $*" >&2
  exit 1
}

usage() {
  cat <<'EOF'
Usage: sh install.sh [options]

Options:
  --source-dir <path>     Uploaded source directory. Defaults to the directory that contains install.sh.
  --install-dir <path>    Runtime directory. Default: /opt/autoexecra
  --config-dir <path>     Persistent config directory. Default: /etc/autoexecra
  --service-name <name>   systemd service file name. Default: autoexecra-gateway.service
  --python-cmd <cmd>      Python executable to use. Default: python3
  --model-level <n>       Default model level written to deploy/autoexecra.env
  --host <host>           Gateway host written to deploy/autoexecra.env
  --port <port>           Gateway port written to deploy/autoexecra.env
  --refresh-config        Overwrite the persistent config file from SOURCE_DIR/config.json if present
  --skip-start            Install files only; do not enable or restart systemd
  --help                  Show this help message

Config rules:
  1. If /etc/autoexecra/config.json already exists, keep it unless --refresh-config is given.
  2. If SOURCE_DIR/config.json exists, use it as the seed config.
  3. Otherwise fall back to SOURCE_DIR/config.example.json.
EOF
}

while [ "$#" -gt 0 ]; do
  case "$1" in
    --help|-h)
      usage
      exit 0
      ;;
    --source-dir)
      SOURCE_DIR="$2"
      shift 2
      ;;
    --install-dir)
      INSTALL_DIR="$2"
      shift 2
      ;;
    --config-dir)
      CONFIG_DIR="$2"
      shift 2
      ;;
    --service-name)
      SERVICE_NAME="$2"
      shift 2
      ;;
    --python-cmd)
      PYTHON_CMD="$2"
      shift 2
      ;;
    --model-level)
      MODEL_LEVEL="$2"
      shift 2
      ;;
    --host)
      GATEWAY_HOST="$2"
      shift 2
      ;;
    --port)
      GATEWAY_PORT="$2"
      shift 2
      ;;
    --refresh-config)
      REFRESH_CONFIG=1
      shift 1
      ;;
    --skip-start)
      START_SERVICE=0
      shift 1
      ;;
    *)
      fail "unknown argument: $1"
      ;;
  esac
done

if [ -z "$SOURCE_DIR" ]; then
  SOURCE_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
else
  SOURCE_DIR=$(CDPATH= cd -- "$SOURCE_DIR" && pwd)
fi

if [ "$(id -u)" -ne 0 ]; then
  fail "install.sh must be run as root"
fi

install_packages() {
  if command -v apt-get >/dev/null 2>&1; then
    export DEBIAN_FRONTEND=noninteractive
    apt-get update
    apt-get install -y "$@"
    return 0
  fi
  if command -v dnf >/dev/null 2>&1; then
    dnf install -y "$@"
    return 0
  fi
  if command -v yum >/dev/null 2>&1; then
    yum install -y "$@"
    return 0
  fi
  if command -v zypper >/dev/null 2>&1; then
    zypper --non-interactive install "$@"
    return 0
  fi
  if command -v apk >/dev/null 2>&1; then
    apk add --no-cache "$@"
    return 0
  fi
  if command -v opkg >/dev/null 2>&1; then
    opkg update
    opkg install "$@"
    return 0
  fi
  if command -v pacman >/dev/null 2>&1; then
    pacman -Sy --noconfirm "$@"
    return 0
  fi
  return 1
}

ensure_python() {
  if command -v "$PYTHON_CMD" >/dev/null 2>&1; then
    return 0
  fi
  log "Python not found, attempting installation"
  install_packages python3 python3-pip || install_packages python3 py3-pip || fail "unable to install python3"
}

ensure_pip() {
  if "$PYTHON_CMD" -m pip --version >/dev/null 2>&1; then
    return 0
  fi
  log "pip not found, attempting bootstrap"
  "$PYTHON_CMD" -m ensurepip --upgrade >/dev/null 2>&1 || install_packages python3-pip py3-pip || fail "unable to install pip"
}

ensure_venv() {
  if "$PYTHON_CMD" -m venv --help >/dev/null 2>&1; then
    return 0
  fi
  log "venv support not found, attempting installation"
  install_packages python3-venv || install_packages python3-virtualenv || install_packages py3-virtualenv || fail "unable to install venv support"
}

sync_source() {
  mkdir -p "$INSTALL_DIR"
  if [ "$SOURCE_DIR" = "$INSTALL_DIR" ]; then
    return 0
  fi
  log "Syncing source from $SOURCE_DIR to $INSTALL_DIR"
  "$PYTHON_CMD" - "$SOURCE_DIR" "$INSTALL_DIR" <<'PY'
import os
import shutil
import sys

source, target = sys.argv[1:3]
excluded_dirs = {
  '.git', '.venv', '.vscode', '.pytest_cache', '.mypy_cache', '.deps',
  '.tmp-gateway', '.dist', '__pycache__', 'autoexecra.egg-info', 'autoexecra-main'
}
excluded_files = {'.DS_Store'}
excluded_suffixes = {'.pyc', '.pyo'}

for root, dirs, files in os.walk(source):
    rel_root = os.path.relpath(root, source)
    dirs[:] = [name for name in dirs if name not in excluded_dirs]
    destination_root = target if rel_root == '.' else os.path.join(target, rel_root)
    os.makedirs(destination_root, exist_ok=True)
    for name in files:
        if name in excluded_files or any(name.endswith(suffix) for suffix in excluded_suffixes):
            continue
        src_path = os.path.join(root, name)
        rel_path = os.path.relpath(src_path, source)
        if any(part in excluded_dirs for part in rel_path.split(os.sep)):
            continue
        dst_path = os.path.join(target, rel_path)
        os.makedirs(os.path.dirname(dst_path), exist_ok=True)
        shutil.copy2(src_path, dst_path)
PY
}

install_requirements() {
  runtime_python="$PYTHON_CMD"
  log "Installing runtime dependencies"
  if "$PYTHON_CMD" -m pip install -r "$INSTALL_DIR/requirements.txt" >&2; then
    printf '%s' "$runtime_python"
    return 0
  fi

  log "System pip install failed, falling back to virtual environment"
  ensure_venv
  if [ ! -x "$INSTALL_DIR/.venv/bin/python" ]; then
    "$PYTHON_CMD" -m venv "$INSTALL_DIR/.venv"
  fi
  "$INSTALL_DIR/.venv/bin/python" -m pip install --upgrade pip >&2
  "$INSTALL_DIR/.venv/bin/python" -m pip install -r "$INSTALL_DIR/requirements.txt" >&2
  printf '%s' "$INSTALL_DIR/.venv/bin/python"
}

sync_config() {
  target_config="$CONFIG_DIR/config.json"
  source_config="$SOURCE_DIR/config.json"
  example_config="$SOURCE_DIR/config.example.json"

  if [ -f "$target_config" ] && [ "$REFRESH_CONFIG" -ne 1 ]; then
    log "Keeping existing config: $target_config"
    return 0
  fi

  if [ -f "$source_config" ]; then
    log "Installing config from $source_config"
    cp "$source_config" "$target_config"
    return 0
  fi

  if [ -f "$example_config" ]; then
    if [ -f "$target_config" ]; then
      log "SOURCE_DIR/config.json not found; leaving existing config unchanged"
      return 0
    fi
    log "Seeding config from $example_config"
    cp "$example_config" "$target_config"
    return 0
  fi

  fail "no config source found; expected $source_config or $example_config"
}

write_runtime_files() {
  runtime_python="$1"
  mkdir -p "$CONFIG_DIR" "$INSTALL_DIR/deploy"

  sync_config

  ln -sfn "$CONFIG_DIR/config.json" "$INSTALL_DIR/config.json"

  cat > "$INSTALL_DIR/deploy/autoexecra.env" <<EOF
AUTOEXECRA_PYTHON=$runtime_python
AUTOEXECRA_CONFIG=$CONFIG_DIR/config.json
AUTOEXECRA_MODEL_LEVEL=$MODEL_LEVEL
AUTOEXECRA_HOST=$GATEWAY_HOST
AUTOEXECRA_PORT=$GATEWAY_PORT
EOF

  cat > "/etc/systemd/system/$SERVICE_NAME" <<EOF
[Unit]
Description=Autoexecra Embedded Gateway
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=root
Group=root
WorkingDirectory=$INSTALL_DIR
EnvironmentFile=$INSTALL_DIR/deploy/autoexecra.env
ExecStart=/bin/sh -lc '"\${AUTOEXECRA_PYTHON:-python3}" -m autoexecra --config "\${AUTOEXECRA_CONFIG}" --model-level "\${AUTOEXECRA_MODEL_LEVEL:-1}" gateway --host "\${AUTOEXECRA_HOST:-0.0.0.0}" --port "\${AUTOEXECRA_PORT:-8080}"'
Restart=always
RestartSec=5
KillSignal=SIGINT
TimeoutStopSec=20
NoNewPrivileges=true
PrivateTmp=true

[Install]
WantedBy=multi-user.target
EOF
}

validate_runtime() {
  runtime_python="$1"
  "$runtime_python" - <<'PY' "$GATEWAY_PORT"
import json
import sys
import time
import urllib.request

port = int(sys.argv[1])
base = f"http://127.0.0.1:{port}"
last_error = None
for _ in range(30):
    try:
        with urllib.request.urlopen(base + "/healthz", timeout=10) as response:
            health = json.loads(response.read().decode("utf-8"))
        break
    except Exception as exc:
        last_error = repr(exc)
        time.sleep(1)
else:
    raise SystemExit(f"healthz not reachable: {last_error}")

with urllib.request.urlopen(base + "/api/status", timeout=10) as response:
    status = json.loads(response.read().decode("utf-8"))

print(json.dumps({"healthz": health, "status": status}, ensure_ascii=False, indent=2))
PY
}

ensure_python
ensure_pip
sync_source
RUNTIME_PYTHON=$(install_requirements)
write_runtime_files "$RUNTIME_PYTHON"

if [ "$START_SERVICE" -eq 1 ]; then
  log "Reloading and starting systemd service"
  systemctl daemon-reload
  systemctl enable "$SERVICE_NAME"
  systemctl restart "$SERVICE_NAME"
  systemctl status "$SERVICE_NAME" --no-pager

  log "Running local runtime checks"
  validate_runtime "$RUNTIME_PYTHON"
else
  log "Skipping service start because --skip-start was requested"
fi

log "Deployment complete"