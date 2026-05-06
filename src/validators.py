from __future__ import annotations

import re
from pathlib import Path
from typing import Callable

from src.models import TestStep, ValidationResult


class StepValidator:
    @staticmethod
    def validate(
        step: TestStep,
        exit_code: int,
        stdout: str,
        stderr: str,
        working_dir: str,
        path_exists: Callable[[str, str], bool] | None = None,
    ) -> ValidationResult:
        reasons: list[str] = []

        if step.expect.exit_code is not None and exit_code != int(step.expect.exit_code):
            reasons.append(f"exit_code expected {step.expect.exit_code}, got {exit_code}")
        if step.expect.contains and step.expect.contains not in stdout:
            reasons.append(f"stdout missing expected text: {step.expect.contains}")
        if step.expect.not_contains and step.expect.not_contains in stdout:
            reasons.append(f"stdout contains forbidden text: {step.expect.not_contains}")
        if step.expect.regex and not re.search(step.expect.regex, stdout, flags=re.MULTILINE):
            reasons.append(f"stdout regex not matched: {step.expect.regex}")
        if step.expect.stderr_contains and step.expect.stderr_contains not in stderr:
            reasons.append(f"stderr missing expected text: {step.expect.stderr_contains}")
        if step.expect.file_exists:
            if path_exists is not None:
                if not path_exists(step.expect.file_exists, working_dir):
                    reasons.append(f"expected file does not exist: {step.expect.file_exists}")
            else:
                target = Path(step.expect.file_exists)
                if not target.is_absolute():
                    target = Path(working_dir) / target
                if not target.exists():
                    reasons.append(f"expected file does not exist: {target}")

        return ValidationResult(passed=not reasons, reason="; ".join(reasons))