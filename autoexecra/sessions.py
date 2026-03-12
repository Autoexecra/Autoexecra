# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 autoexecra contributors
# Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import json
import re
import threading
import uuid
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


SESSION_BUNDLE_SCHEMA = "autoexecra-session-bundle/v1"
LONG_TERM_MEMORY_RECENT_MESSAGES = 20
LONG_TERM_MEMORY_CHUNK_SIZE = 8
LONG_TERM_MEMORY_MAX_CHECKPOINTS = 24
LONG_TERM_MEMORY_MAX_SUMMARIES = 8


def _shorten_text(value: str, limit: int = 120) -> str:
    normalized = " ".join(str(value or "").split())
    if len(normalized) <= limit:
        return normalized
    return normalized[:limit] + "..."


def _message_role_label(role: str) -> str:
    if role == "user":
        return "用户"
    if role == "assistant":
        return "助手"
    return role or "消息"


def _default_memory_state() -> Dict[str, Any]:
    return {
        "version": 1,
        "enabled": True,
        "profile": [],
        "facts": [],
        "summaries": [],
        "checkpoints": [],
        "last_compacted_index": 0,
        "last_compacted_at": None,
    }


class SessionStore:
    def __init__(self, data_dir: str | Path):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.sessions_dir = self.data_dir / "sessions"
        self.sessions_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()

    def _sanitize_session_id(self, session_id: str) -> str:
        sanitized = re.sub(r"[^A-Za-z0-9_.-]", "-", session_id.strip())
        if not sanitized:
            raise ValueError("Session id must not be empty")
        return sanitized[:128]

    def _session_path(self, session_id: str) -> Path:
        safe_id = self._sanitize_session_id(session_id)
        return self.sessions_dir / f"{safe_id}.json"

    def _default_session(self, session_id: str, name: str | None = None) -> Dict[str, Any]:
        now = _utc_now()
        safe_id = self._sanitize_session_id(session_id)
        return {
            "id": safe_id,
            "name": name or safe_id,
            "created_at": now,
            "updated_at": now,
            "messages": [],
            "memory": _default_memory_state(),
            "artifacts": [],
        }

    def _normalize_session(self, session: Dict[str, Any], session_id: str) -> Dict[str, Any]:
        normalized = dict(session)
        normalized["id"] = self._sanitize_session_id(normalized.get("id") or session_id)
        normalized["name"] = normalized.get("name") or normalized["id"]
        normalized.setdefault("created_at", _utc_now())
        normalized.setdefault("updated_at", normalized["created_at"])
        normalized.setdefault("messages", [])
        memory_state = normalized.get("memory")
        if not isinstance(memory_state, dict):
            memory_state = {}
        normalized["memory"] = {
            **_default_memory_state(),
            **memory_state,
        }
        artifacts = normalized.get("artifacts")
        normalized["artifacts"] = artifacts if isinstance(artifacts, list) else []
        return normalized

    def create_session(self, session_id: str | None = None, name: str | None = None) -> Dict[str, Any]:
        if session_id and session_id.strip():
            candidate = session_id
        else:
            stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
            candidate = f"session-{stamp}-{uuid.uuid4().hex[:4]}"
        session = self._default_session(candidate, name=name)
        return self.save_session(session)

    def load_session(self, session_id: str) -> Dict[str, Any]:
        path = self._session_path(session_id)
        with self._lock:
            if not path.exists():
                return self._default_session(session_id)
            session = json.loads(path.read_text(encoding="utf-8"))
            return self._normalize_session(session, session_id)

    def save_session(self, session: Dict[str, Any]) -> Dict[str, Any]:
        session = self._normalize_session(session, session.get("id", "session"))
        path = self._session_path(session["id"])
        session["updated_at"] = _utc_now()
        with self._lock:
            path.write_text(json.dumps(session, ensure_ascii=False, indent=2), encoding="utf-8")
        return session

    def update_session_metadata(self, session_id: str, name: str | None = None) -> Dict[str, Any]:
        session = self.load_session(session_id)
        if name is not None:
            session["name"] = name.strip() or session["id"]
        return self.save_session(session)

    def delete_session(self, session_id: str) -> bool:
        """Delete a session file. Main session cannot be deleted."""
        if session_id == 'main':
            return False
        path = self._session_path(session_id)
        with self._lock:
            if path.exists():
                path.unlink()
                return True
        return False

    def list_sessions(self) -> List[Dict[str, Any]]:
        sessions: List[Dict[str, Any]] = []
        with self._lock:
            for path in sorted(self.sessions_dir.glob("*.json")):
                try:
                    session = json.loads(path.read_text(encoding="utf-8"))
                except json.JSONDecodeError:
                    continue
                sessions.append(
                    {
                        "id": session.get("id", path.stem),
                        "name": session.get("name") or session.get("id", path.stem),
                        "updated_at": session.get("updated_at", ""),
                        "created_at": session.get("created_at", ""),
                        "message_count": len(session.get("messages", [])),
                        "memory_count": len((session.get("memory", {}) or {}).get("facts", [])) + len((session.get("memory", {}) or {}).get("summaries", [])),
                        "last_message": (session.get("messages", [])[-1].get("content", "")[:120] if session.get("messages") else ""),
                    }
                )
        sessions.sort(key=lambda item: item.get("updated_at", ""), reverse=True)
        return sessions

    def append_message(self, session_id: str, role: str, content: str, meta: Dict[str, Any] | None = None) -> Dict[str, Any]:
        session = self.load_session(session_id)
        session["messages"].append(
            {
                "id": uuid.uuid4().hex,
                "role": role,
                "content": content,
                "created_at": _utc_now(),
                "meta": meta or {},
            }
        )
        saved = self.save_session(session)
        return self.compact_long_term_memory(session_id=saved["id"])

    def inject_message(self, session_id: str, content: str, role: str = "assistant") -> Dict[str, Any]:
        return self.append_message(session_id, role=role, content=content, meta={"injected": True})

    def _build_checkpoint_summary(self, messages: List[Dict[str, Any]]) -> str:
        lines: List[str] = []
        for message in messages:
            role = _message_role_label(str(message.get("role") or ""))
            content = _shorten_text(str(message.get("content") or ""), 100)
            if content:
                lines.append(f"{role}: {content}")
        return "\n".join(lines[:6])

    def _refresh_memory_summaries(self, memory: Dict[str, Any]) -> None:
        checkpoints = memory.get("checkpoints") or []
        memory["summaries"] = [
            {
                "checkpoint_id": checkpoint.get("id"),
                "summary": checkpoint.get("summary", ""),
                "message_count": checkpoint.get("message_count", 0),
                "created_at": checkpoint.get("created_at"),
            }
            for checkpoint in checkpoints[-LONG_TERM_MEMORY_MAX_SUMMARIES:]
        ]

    def compact_long_term_memory(self, session_id: str) -> Dict[str, Any]:
        session = self.load_session(session_id)
        memory = session.get("memory", {})
        if not memory.get("enabled", True):
            return session

        messages = session.get("messages", [])
        max_compactable = max(0, len(messages) - LONG_TERM_MEMORY_RECENT_MESSAGES)
        last_compacted_index = int(memory.get("last_compacted_index") or 0)
        changed = False

        while last_compacted_index + LONG_TERM_MEMORY_CHUNK_SIZE <= max_compactable:
            chunk = messages[last_compacted_index:last_compacted_index + LONG_TERM_MEMORY_CHUNK_SIZE]
            if not chunk:
                break
            memory.setdefault("checkpoints", []).append(
                {
                    "id": uuid.uuid4().hex,
                    "created_at": _utc_now(),
                    "range": {
                        "start": last_compacted_index,
                        "end": last_compacted_index + len(chunk) - 1,
                    },
                    "start_message_id": chunk[0].get("id"),
                    "end_message_id": chunk[-1].get("id"),
                    "message_count": len(chunk),
                    "summary": self._build_checkpoint_summary(chunk),
                }
            )
            last_compacted_index += len(chunk)
            changed = True

        if not changed:
            return session

        memory["checkpoints"] = memory.get("checkpoints", [])[-LONG_TERM_MEMORY_MAX_CHECKPOINTS:]
        memory["last_compacted_index"] = last_compacted_index
        memory["last_compacted_at"] = _utc_now()
        self._refresh_memory_summaries(memory)
        session["memory"] = memory
        return self.save_session(session)

    def build_memory_prompt(self, session_id: str) -> str:
        session = self.compact_long_term_memory(session_id)
        memory = session.get("memory", {})
        if not memory.get("enabled", True):
            return ""

        sections: List[str] = []
        profile = [str(item).strip() for item in memory.get("profile", []) if str(item).strip()]
        facts = [str(item).strip() for item in memory.get("facts", []) if str(item).strip()]
        summaries = memory.get("summaries", []) or []
        checkpoints = memory.get("checkpoints", []) or []

        if profile:
            sections.append("长期画像:\n- " + "\n- ".join(profile[:8]))
        if facts:
            sections.append("长期事实:\n- " + "\n- ".join(facts[:12]))
        if summaries:
            sections.append(
                "历史摘要:\n" + "\n".join(
                    f"- {str(item.get('summary') or '').strip()}"
                    for item in summaries[-LONG_TERM_MEMORY_MAX_SUMMARIES:]
                    if str(item.get("summary") or "").strip()
                )
            )
        elif checkpoints:
            sections.append(
                "历史检查点:\n" + "\n".join(
                    f"- {str(item.get('summary') or '').strip()}"
                    for item in checkpoints[-4:]
                    if str(item.get("summary") or "").strip()
                )
            )

        if not sections:
            return ""
        return "以下内容是当前会话的长期记忆，请在回答时继承这些上下文，并与最近消息一起使用。\n\n" + "\n\n".join(sections)

    def transcript(self, session_id: str) -> List[Dict[str, str]]:
        session = self.compact_long_term_memory(session_id)
        transcript = []
        memory_prompt = self.build_memory_prompt(session_id)
        if memory_prompt:
            transcript.append({"role": "system", "content": memory_prompt})
        recent_messages = session.get("messages", [])[-LONG_TERM_MEMORY_RECENT_MESSAGES:]
        for message in recent_messages:
            role = message.get("role")
            if role not in {"user", "assistant", "system"}:
                continue
            transcript.append({"role": role, "content": message.get("content", "")})
        return transcript

    def export_session(self, session_id: str) -> Dict[str, Any]:
        session = self.load_session(session_id)
        return {
            "schema_version": SESSION_BUNDLE_SCHEMA,
            "exported_at": _utc_now(),
            "session": deepcopy(session),
        }

    def import_session(
        self,
        bundle: Dict[str, Any],
        *,
        overwrite: bool = False,
        session_id: str | None = None,
        name: str | None = None,
    ) -> Dict[str, Any]:
        if not isinstance(bundle, dict):
            raise ValueError("Import bundle must be a JSON object.")
        schema_version = str(bundle.get("schema_version") or "")
        if schema_version and schema_version != SESSION_BUNDLE_SCHEMA:
            raise ValueError(f"Unsupported session bundle schema: {schema_version}")

        raw_session = bundle.get("session")
        if not isinstance(raw_session, dict):
            raise ValueError("Session bundle is missing a valid session payload.")

        requested_id = session_id or raw_session.get("id") or f"session-{uuid.uuid4().hex[:8]}"
        normalized_id = self._sanitize_session_id(str(requested_id))
        imported = self._normalize_session(raw_session, normalized_id)
        imported["id"] = normalized_id
        if name is not None:
            imported["name"] = name.strip() or imported["id"]

        with self._lock:
            destination = self._session_path(imported["id"])
            if destination.exists() and not overwrite:
                base_id = imported["id"]
                suffix = 1
                while destination.exists():
                    imported["id"] = f"{base_id}-import-{suffix}"
                    destination = self._session_path(imported["id"])
                    suffix += 1
                if name is None and imported.get("name") == raw_session.get("id"):
                    imported["name"] = imported["id"]
            destination.write_text(json.dumps(imported, ensure_ascii=False, indent=2), encoding="utf-8")

        return self.load_session(imported["id"])
