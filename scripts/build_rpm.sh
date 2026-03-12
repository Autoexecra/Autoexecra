#!/bin/sh
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 autoexecra contributors
# Licensed under the Apache License, Version 2.0.

set -eu

SOURCE_DIR="/var/lib/autoexecra/autoexecra-main"
OUTPUT_DIR="/var/lib/autoexecra/rpms"
INSTALL_DIR="/opt/autoexecra"
CONFIG_DIR="/etc/autoexecra"
SERVICE_NAME="autoexecra-gateway.service"
PACKAGE_NAME="autoexecra"
RELEASE="1"

log() {
  printf '%s\n' "[autoexecra-rpm] $*" >&2
}

fail() {
  printf '%s\n' "[autoexecra-rpm] ERROR: $*" >&2
  exit 1
}

usage() {
  cat <<'EOF'
Usage: sh scripts/build_rpm.sh [options]

Options:
  --source-dir <path>    Source tree to package. Default: /var/lib/autoexecra/autoexecra-main
  --output-dir <path>    Directory for generated RPMs. Default: /var/lib/autoexecra/rpms
  --install-dir <path>   Runtime install path inside the RPM. Default: /opt/autoexecra
  --config-dir <path>    Persistent config path inside the RPM. Default: /etc/autoexecra
  --service-name <name>  systemd service name. Default: autoexecra-gateway.service
  --release <value>      RPM release value. Default: 1
  --help                 Show this help message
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
    --output-dir)
      OUTPUT_DIR="$2"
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
    --release)
      RELEASE="$2"
      shift 2
      ;;
    *)
      fail "unknown argument: $1"
      ;;
  esac
done

command -v rpmbuild >/dev/null 2>&1 || fail "rpmbuild is required"
command -v tar >/dev/null 2>&1 || fail "tar is required"

SOURCE_DIR=$(CDPATH= cd -- "$SOURCE_DIR" && pwd)
mkdir -p "$OUTPUT_DIR"
OUTPUT_DIR=$(CDPATH= cd -- "$OUTPUT_DIR" && pwd)

[ -f "$SOURCE_DIR/pyproject.toml" ] || fail "pyproject.toml not found under $SOURCE_DIR"

VERSION=$(python3 - <<'PY' "$SOURCE_DIR/pyproject.toml"
import pathlib
import re
import sys

text = pathlib.Path(sys.argv[1]).read_text(encoding='utf-8')
match = re.search(r'^version\s*=\s*"([^"]+)"', text, re.MULTILINE)
if not match:
    raise SystemExit('version not found in pyproject.toml')
print(match.group(1))
PY
)

BUILD_ROOT=$(mktemp -d "${TMPDIR:-/tmp}/autoexecra-rpmbuild.XXXXXX")
trap 'rm -rf "$BUILD_ROOT"' EXIT INT TERM

TOPDIR="$BUILD_ROOT/topdir"
STAGED_ROOT="$BUILD_ROOT/${PACKAGE_NAME}-${VERSION}"
mkdir -p "$TOPDIR/BUILD" "$TOPDIR/RPMS" "$TOPDIR/SOURCES" "$TOPDIR/SPECS" "$TOPDIR/SRPMS" "$STAGED_ROOT"

log "Staging source tree from $SOURCE_DIR"
tar \
  --exclude='.git' \
  --exclude='.venv' \
  --exclude='.vscode' \
  --exclude='.pytest_cache' \
  --exclude='.mypy_cache' \
  --exclude='.deps' \
  --exclude='.tmp-gateway' \
  --exclude='.dist' \
  --exclude='__pycache__' \
  --exclude='*.pyc' \
  --exclude='*.pyo' \
  --exclude='*.rpm' \
  --exclude='autoexecra-main/.git' \
  -cf - -C "$SOURCE_DIR" . | tar -xf - -C "$STAGED_ROOT"

if [ ! -f "$STAGED_ROOT/config.json" ] && [ -f "$STAGED_ROOT/config.example.json" ]; then
  cp "$STAGED_ROOT/config.example.json" "$STAGED_ROOT/config.json"
fi

TARBALL="$TOPDIR/SOURCES/${PACKAGE_NAME}-${VERSION}.tar.gz"
tar -czf "$TARBALL" -C "$BUILD_ROOT" "${PACKAGE_NAME}-${VERSION}"

SPEC_FILE="$TOPDIR/SPECS/${PACKAGE_NAME}.spec"
cat > "$SPEC_FILE" <<EOF
Name:           ${PACKAGE_NAME}
Version:        ${VERSION}
Release:        ${RELEASE}%{?dist}
Summary:        Embedded Linux operations gateway
License:        Apache-2.0
BuildArch:      noarch
Source0:        %{name}-%{version}.tar.gz
AutoReqProv:    no
Requires:       /bin/sh

%description
Autoexecra is a lightweight embedded Linux operations gateway packaged for RPM-based targets.

%prep
%setup -q

%build

%install
mkdir -p %{buildroot}${INSTALL_DIR}
cp -a . %{buildroot}${INSTALL_DIR}/
rm -rf %{buildroot}${INSTALL_DIR}/.git %{buildroot}${INSTALL_DIR}/.venv %{buildroot}${INSTALL_DIR}/.vscode
find %{buildroot}${INSTALL_DIR} -name '__pycache__' -type d -prune -exec rm -rf {} +
find %{buildroot}${INSTALL_DIR} -name '*.pyc' -delete
find %{buildroot}${INSTALL_DIR} -name '*.pyo' -delete
mkdir -p %{buildroot}${CONFIG_DIR}
if [ -f config.json ]; then
  install -m 600 config.json %{buildroot}${CONFIG_DIR}/config.json
elif [ -f config.example.json ]; then
  install -m 600 config.example.json %{buildroot}${CONFIG_DIR}/config.json
fi

%post
if [ -x ${INSTALL_DIR}/install.sh ]; then
  /bin/sh ${INSTALL_DIR}/install.sh --source-dir ${INSTALL_DIR} --install-dir ${INSTALL_DIR} --config-dir ${CONFIG_DIR} --service-name ${SERVICE_NAME}
fi

%preun
if [ "\$1" -eq 0 ] && command -v systemctl >/dev/null 2>&1; then
  systemctl disable --now ${SERVICE_NAME} >/dev/null 2>&1 || true
fi

%postun
if command -v systemctl >/dev/null 2>&1; then
  systemctl daemon-reload >/dev/null 2>&1 || true
fi

%files
%defattr(-,root,root,-)
${INSTALL_DIR}
%dir ${CONFIG_DIR}
%config(noreplace) ${CONFIG_DIR}/config.json

%changelog
* Thu Mar 12 2026 autoexecra contributors - ${VERSION}-${RELEASE}
- Automated RPM build for embedded deployment
EOF

log "Building RPM package"
rpmbuild --define "_topdir $TOPDIR" -ba "$SPEC_FILE"

RPM_PATH=$(find "$TOPDIR/RPMS" -type f -name '*.rpm' ! -name '*.src.rpm' | sort | tail -n 1)
[ -n "$RPM_PATH" ] || fail "no RPM was generated"
FINAL_RPM="$OUTPUT_DIR/$(basename "$RPM_PATH")"
cp "$RPM_PATH" "$FINAL_RPM"

log "RPM ready: $FINAL_RPM"
printf '%s\n' "$FINAL_RPM"