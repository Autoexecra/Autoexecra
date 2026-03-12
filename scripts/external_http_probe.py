# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 autoexecra contributors
# Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request


def call(base_url: str, path: str, method: str = "GET", payload: dict | None = None) -> tuple[int, str]:
    data = None
    headers: dict[str, str] = {}
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(base_url + path, data=data, method=method, headers=headers)
    with urllib.request.urlopen(request, timeout=120) as response:
        return response.status, response.read().decode("utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Probe an autoexecra gateway from an external host")
    parser.add_argument("--base-url", required=True)
    args = parser.parse_args()

    base_url = args.base_url.rstrip("/")
    try:
        summary: dict[str, object] = {}
        summary["healthz"] = json.loads(call(base_url, "/healthz")[1])
        summary["status"] = json.loads(call(base_url, "/api/status")[1])
        summary["inject"] = json.loads(
            call(
                base_url,
                "/api/chat.inject",
                method="POST",
                payload={"session_id": "external-demo", "content": "hello from external probe"},
            )[1]
        )
        summary["agent"] = json.loads(
            call(
                base_url,
                "/api/agent",
                method="POST",
                payload={"session_id": "external-demo", "message": "请读取 /etc/os-release 并总结系统版本"},
            )[1]
        )
        summary["session"] = json.loads(call(base_url, "/api/sessions/external-demo")[1])
        summary["webhook"] = json.loads(
            call(
                base_url,
                "/api/webhook/external-hook",
                method="POST",
                payload={"message": "Webhook from external probe", "auto_reply": True},
            )[1]
        )
        index_status, index_body = call(base_url, "/")
        summary["index"] = {
            "status": index_status,
            "has_brand": "autoexecra" in index_body,
            "length": len(index_body),
        }
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        print(json.dumps({"ok": False, "error": f"HTTP {exc.code}", "body": body}, ensure_ascii=False, indent=2))
        return 1
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        return 1

    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())