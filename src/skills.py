from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Tuple

from src.models import TestStep
from src.test_runner import TestStepLoader


class SkillManager:
    def __init__(self, skills_dir: str, config: Dict | None = None):
        self.skills_dir = Path(skills_dir)
        self.skills_dir.mkdir(parents=True, exist_ok=True)
        self.example_skills_dir = self.skills_dir.parent / "examples" / "skills"
        self.config = config or {}

    def _entries(self) -> Dict[str, Dict]:
        return self.config.get("skills", {}).get("entries", {})

    def is_skill_enabled(self, name: str) -> bool:
        return bool(self._entries().get(name, {}).get("enabled", True))

    def describe_skill(self, name: str) -> Dict:
        skill = self.load_skill(name, include_disabled=True)
        return {
            "name": name,
            "enabled": self.is_skill_enabled(name),
            "description": str(skill.get("description", "")),
            "pre_step_count": len(skill.get("pre_steps", [])),
            "failure_step_count": len(skill.get("failure_steps", [])),
            "format": str(skill.get("format", "unknown")),
            "has_test_steps_template": bool(skill.get("test_steps_template")),
            "source": self._skill_source(name),
        }

    def list_skills(self, detailed: bool = False) -> List:
        ordered = sorted(self._skill_sources())
        if not detailed:
            return ordered
        return [self.describe_skill(name) for name in ordered]

    def load_skill(self, name: str, include_disabled: bool = False) -> Dict:
        if not include_disabled and not self.is_skill_enabled(name):
            return {}
        skill_sources = self._skill_sources()
        file_path = skill_sources.get(name)
        if not file_path:
            return {}
        if file_path.is_dir():
            return self._load_markdown_skill(file_path / "SKILL.md", name)
        if file_path.name.endswith(".skill.json"):
            return self._load_json_skill(file_path, name)
        if file_path.name.endswith(".skill.md"):
            return self._load_markdown_skill(file_path, name)
        return {}

    def build_pre_steps(self, skills: List[str]) -> List[TestStep]:
        pre_steps: List[TestStep] = []
        for skill_name in skills:
            skill = self.load_skill(skill_name)
            for idx, item in enumerate(skill.get("pre_steps", []), start=1):
                pre_steps.append(TestStepLoader.step_from_dict(item, idx=idx, prefix=f"skill_{skill_name}"))
        return pre_steps

    def build_failure_steps(self, skills: List[str]) -> List[TestStep]:
        failure_steps: List[TestStep] = []
        for skill_name in skills:
            skill = self.load_skill(skill_name)
            payload = skill.get("failure_steps") or skill.get("pre_steps", [])
            for idx, item in enumerate(payload, start=1):
                failure_steps.append(TestStepLoader.step_from_dict(item, idx=idx, prefix=f"failure_{skill_name}"))
        return failure_steps

    def apply_pre_steps(self, skills: List[str], original_steps: List[Dict]) -> List[Dict]:
        prepended: List[Dict] = []
        for skill_name in skills:
            skill = self.load_skill(skill_name)
            prepended.extend(skill.get("pre_steps", []))
        return prepended + original_steps

    def write_generated_skill(self, file_name: str, content: Dict) -> str:
        file_path = self.skills_dir / file_name
        file_path.write_text(json.dumps(content, ensure_ascii=False, indent=2), encoding="utf-8")
        return str(file_path)

    def generation_inputs(self, skills: List[str]) -> List[Dict[str, Any]]:
        payload: List[Dict[str, Any]] = []
        for name in skills:
            skill = self.load_skill(name, include_disabled=True)
            if skill:
                payload.append(skill)
        return payload

    def _skill_source(self, name: str) -> str:
        source = self._skill_sources().get(name)
        return str(source) if source else ""

    def _skill_sources(self) -> Dict[str, Path]:
        sources: Dict[str, Path] = {}
        for directory in (self.skills_dir, self.example_skills_dir):
            if not directory.exists():
                continue
            for entry in sorted(directory.iterdir(), key=lambda item: item.name):
                resolved = self._resolve_skill_source(entry)
                if not resolved:
                    continue
                name, source_path = resolved
                if name not in sources:
                    sources[name] = source_path
        return sources

    def _resolve_skill_source(self, entry: Path) -> Tuple[str, Path] | None:
        if entry.is_file() and entry.name.endswith(".skill.json"):
            return entry.name[: -len(".skill.json")], entry
        if entry.is_file() and entry.name.endswith(".skill.md"):
            name = self._extract_markdown_name(entry) or entry.name[: -len(".skill.md")]
            return name, entry
        if entry.is_dir() and (entry / "SKILL.md").exists():
            name = self._extract_markdown_name(entry / "SKILL.md") or entry.name
            return name, entry
        return None

    def _extract_markdown_name(self, file_path: Path) -> str:
        try:
            frontmatter, _ = self._parse_frontmatter(file_path.read_text(encoding="utf-8"))
        except Exception:
            return ""
        return str(frontmatter.get("name", "")).strip()

    def _load_json_skill(self, file_path: Path, fallback_name: str) -> Dict[str, Any]:
        payload = json.loads(file_path.read_text(encoding="utf-8"))
        metadata = payload.get("metadata", {})
        if not isinstance(metadata, dict):
            metadata = {}
        template = payload.get("test_steps_template", {})
        return {
            "name": str(payload.get("name", fallback_name)),
            "description": str(payload.get("description", "")),
            "format": "json",
            "source": str(file_path),
            "instructions": str(payload.get("instructions", payload.get("description", ""))),
            "metadata": metadata,
            "pre_steps": list(payload.get("pre_steps", [])),
            "failure_steps": list(payload.get("failure_steps", payload.get("pre_steps", []))),
            "test_steps_template": template if isinstance(template, dict) else {},
        }

    def _load_markdown_skill(self, file_path: Path, fallback_name: str) -> Dict[str, Any]:
        frontmatter, body = self._parse_frontmatter(file_path.read_text(encoding="utf-8"))
        metadata = frontmatter.get("metadata", {})
        if not isinstance(metadata, dict):
            metadata = {}
        format_name = "cowagent" if file_path.name == "SKILL.md" else "markdown"
        return {
            "name": str(frontmatter.get("name", fallback_name)),
            "description": str(frontmatter.get("description", "")),
            "format": format_name,
            "source": str(file_path),
            "instructions": body.strip(),
            "metadata": metadata,
            "pre_steps": self._load_sidecar_json(file_path, frontmatter, "pre_steps", []),
            "failure_steps": self._load_sidecar_json(file_path, frontmatter, "failure_steps", []),
            "test_steps_template": self._load_sidecar_json(file_path, frontmatter, "test_steps_template", {}),
        }

    def _load_sidecar_json(self, file_path: Path, frontmatter: Dict[str, Any], key: str, default):
        candidates: List[Path] = []
        mapping = {
            "pre_steps": "pre_steps.json",
            "failure_steps": "failure_steps.json",
            "test_steps_template": "test_steps.template.json",
        }
        custom_name = str(frontmatter.get(f"{key}_file", "")).strip()
        if custom_name:
            candidates.append(file_path.parent / custom_name)
        elif file_path.name == "SKILL.md":
            candidates.append(file_path.parent / mapping[key])
        else:
            stem = file_path.name[: -len(".skill.md")]
            candidates.append(file_path.parent / f"{stem}.{mapping[key]}")

        for candidate in candidates:
            if candidate.exists():
                try:
                    return json.loads(candidate.read_text(encoding="utf-8"))
                except Exception:
                    return default
        return default

    @staticmethod
    def _parse_frontmatter(text: str) -> Tuple[Dict[str, Any], str]:
        lines = text.splitlines()
        if not lines or lines[0].strip() != "---":
            return {}, text

        end_index = None
        for index in range(1, len(lines)):
            if lines[index].strip() == "---":
                end_index = index
                break
        if end_index is None:
            return {}, text

        frontmatter: Dict[str, Any] = {}
        for raw_line in lines[1:end_index]:
            line = raw_line.strip()
            if not line or line.startswith("#") or ":" not in line:
                continue
            key, value = line.split(":", 1)
            frontmatter[key.strip()] = SkillManager._parse_frontmatter_value(value.strip())
        body = "\n".join(lines[end_index + 1 :])
        return frontmatter, body

    @staticmethod
    def _parse_frontmatter_value(value: str) -> Any:
        if value == "":
            return ""
        lowered = value.lower()
        if lowered == "true":
            return True
        if lowered == "false":
            return False
        if value.startswith(("{", "[")):
            try:
                return json.loads(value)
            except json.JSONDecodeError:
                return value
        if (value.startswith('"') and value.endswith('"')) or (value.startswith("'") and value.endswith("'")):
            return value[1:-1]
        return value
