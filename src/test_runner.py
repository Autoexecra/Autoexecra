from __future__ import annotations

__test__ = False

import json
import os
import posixpath
import shlex
import subprocess
import time
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Tuple

from src.models import StepExpect, StepResult, TestPlan, TestRunResult, TestStep
from src.validators import StepValidator


class LocalCommandExecutor:
    def __init__(self, working_dir: str):
        self.working_dir = str(Path(working_dir).resolve())

    def resolve_working_dir(self, cwd: str) -> str:
        if not cwd:
            return self.working_dir
        target = Path(cwd)
        if not target.is_absolute():
            target = Path(self.working_dir) / target
        target.mkdir(parents=True, exist_ok=True)
        return str(target.resolve())

    def run(self, command: str, cwd: str, env: Dict[str, str], timeout: int) -> Dict:
        working_dir = self.resolve_working_dir(cwd)
        merged_env = os.environ.copy()
        merged_env.update(env)
        completed = subprocess.run(
            command,
            shell=True,
            cwd=working_dir,
            env=merged_env,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        return {
            "exit_code": completed.returncode,
            "stdout": completed.stdout,
            "stderr": completed.stderr,
            "working_dir": working_dir,
        }

    def path_exists(self, target_path: str, working_dir: str) -> bool:
        target = Path(target_path)
        if not target.is_absolute():
            target = Path(working_dir) / target
        return target.exists()


class SSHCommandExecutor:
    def __init__(self, profile_name: str, profile: Dict):
        self.profile_name = profile_name
        self.profile = dict(profile)
        self.host = str(self.profile.get("host", "")).strip()
        if not self.host:
            raise ValueError(f"ssh target profile missing host: {profile_name}")
        self.username = str(self.profile.get("username", "")).strip()
        self.port = int(self.profile.get("port", 22))
        self.workspace = str(self.profile.get("workspace", "/tmp/embedded-agent")).strip() or "/tmp/embedded-agent"
        self.ssh_command = str(self.profile.get("ssh_command", "ssh")).strip() or "ssh"
        options = self.profile.get("options", [])
        if isinstance(options, str):
            self.options = shlex.split(options)
        else:
            self.options = [str(item) for item in options]
        self.identity_file = str(self.profile.get("identity_file", "")).strip()

    def resolve_working_dir(self, cwd: str) -> str:
        if not cwd:
            return self.workspace
        if cwd.startswith("/"):
            return posixpath.normpath(cwd)
        return posixpath.normpath(posixpath.join(self.workspace, cwd))

    def run(self, command: str, cwd: str, env: Dict[str, str], timeout: int) -> Dict:
        working_dir = self.resolve_working_dir(cwd)
        remote_command = self._wrap_command(command=command, cwd=working_dir, env=env)
        completed = subprocess.run(
            self._build_argv(remote_command),
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        return {
            "exit_code": completed.returncode,
            "stdout": completed.stdout,
            "stderr": completed.stderr,
            "working_dir": working_dir,
        }

    def path_exists(self, target_path: str, working_dir: str) -> bool:
        resolved = target_path if target_path.startswith("/") else posixpath.join(working_dir, target_path)
        completed = subprocess.run(
            self._build_argv(f"test -e {shlex.quote(resolved)}"),
            capture_output=True,
            text=True,
            timeout=10,
        )
        return completed.returncode == 0

    def _build_argv(self, remote_command: str) -> List[str]:
        argv = [self.ssh_command]
        if self.port:
            argv.extend(["-p", str(self.port)])
        if self.identity_file:
            argv.extend(["-i", self.identity_file])
        argv.extend(self.options)
        argv.append(self._destination())
        argv.append(remote_command)
        return argv

    def _destination(self) -> str:
        if self.username:
            return f"{self.username}@{self.host}"
        return self.host

    @staticmethod
    def _wrap_command(command: str, cwd: str, env: Dict[str, str]) -> str:
        env_prefix = ""
        if env:
            assignments = " ".join(f"{key}={shlex.quote(value)}" for key, value in env.items())
            env_prefix = f"env {assignments} "
        shell_command = f"{env_prefix}/bin/sh -lc {shlex.quote(command)}"
        return f"mkdir -p {shlex.quote(cwd)} && cd {shlex.quote(cwd)} && {shell_command}"


class TestStepLoader:
    @staticmethod
    def load(path: str) -> Tuple[TestPlan, int]:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
        steps: List[TestStep] = []
        complexity_score = 0
        default_executor = str(payload.get("executor", "")).strip()
        default_target_profile = str(payload.get("target_profile", "local")).strip() or "local"

        for idx, item in enumerate(payload.get("steps", []), start=1):
            step = TestStepLoader.step_from_dict(
                item,
                idx=idx,
                default_executor=default_executor,
                default_target_profile=default_target_profile,
            )
            steps.append(step)
            complexity_score += TestStepLoader._step_complexity(step.command)

        if not steps:
            raise ValueError("测试步骤为空: steps 至少包含一条命令")

        difficulty = str(payload.get("difficulty", "auto"))
        target = str(payload.get("target", "embedded-linux"))
        plan_name = str(payload.get("name", "embedded_test_plan"))
        return TestPlan(
            name=plan_name,
            difficulty=difficulty,
            target=target,
            steps=steps,
            description=str(payload.get("description", "")),
            executor=default_executor,
            target_profile=default_target_profile,
            auto_skills=[str(name) for name in payload.get("auto_skills", [])],
        ), complexity_score

    @staticmethod
    def step_from_dict(
        item: Dict,
        idx: int = 1,
        prefix: str = "step",
        default_executor: str = "",
        default_target_profile: str = "local",
    ) -> TestStep:
        expect_data = item.get("expect", {})
        expect = StepExpect(
            contains=str(expect_data.get("contains", "")),
            not_contains=str(expect_data.get("not_contains", "")),
            regex=str(expect_data.get("regex", "")),
            stderr_contains=str(expect_data.get("stderr_contains", "")),
            file_exists=str(expect_data.get("file_exists", "")),
            exit_code=expect_data.get("exit_code", 0),
        )
        return TestStep(
            id=str(item.get("id", f"{prefix}_{idx}")),
            name=str(item.get("name", f"Step {idx}")),
            command=str(item.get("command", "")).strip(),
            executor=str(item.get("executor", default_executor)).strip(),
            target_profile=str(item.get("target_profile", item.get("target", default_target_profile))).strip() or default_target_profile,
            timeout=int(item.get("timeout", 30)),
            cwd=str(item.get("cwd", "")).strip(),
            env={str(key): str(value) for key, value in item.get("env", {}).items()},
            retry=max(0, int(item.get("retry", 0))),
            allow_failure=bool(item.get("allow_failure", False)),
            tags=[str(tag) for tag in item.get("tags", [])],
            on_failure_skills=[str(name) for name in item.get("on_failure_skills", [])],
            expect=expect,
        )

    @staticmethod
    def _step_complexity(command: str) -> int:
        score = 1
        for marker in ("&&", "|", "for ", "while ", "if ", "awk", "sed", "python", "pytest"):
            if marker in command:
                score += 1
        return score


class EmbeddedTestRunner:
    def __init__(self, working_dir: str, config: Dict | None = None):
        self.working_dir = str(Path(working_dir).resolve())
        self.config = config or {}
        self.local_executor = LocalCommandExecutor(self.working_dir)

    def run(self, plan: TestPlan) -> TestRunResult:
        started_at = datetime.now(timezone.utc).isoformat()
        results: List[StepResult] = []

        for step in plan.steps:
            results.append(self.run_step(step))

        finished_at = datetime.now(timezone.utc).isoformat()
        return TestRunResult(
            plan_name=plan.name,
            passed=all(item.passed for item in results),
            started_at=started_at,
            finished_at=finished_at,
            step_results=results,
        )

    def _resolve_executor(self, step: TestStep):
        entries = self.config.get("targets", {}).get("entries", {})
        profile_name = step.target_profile or "local"
        profile = dict(entries.get(profile_name, {}))
        if profile_name == "local" and not profile:
            profile = {"type": "local", "enabled": True}
        if not profile.get("enabled", True):
            raise ValueError(f"target profile disabled: {profile_name}")
        executor_name = (step.executor or str(profile.get("type", "local"))).strip().lower() or "local"
        if executor_name == "local":
            return executor_name, profile_name, self.local_executor
        if executor_name == "ssh":
            return executor_name, profile_name, SSHCommandExecutor(profile_name, profile)
        raise ValueError(f"unsupported executor: {executor_name}")

    def run_step(self, step: TestStep) -> StepResult:
        executor_name, profile_name, executor = self._resolve_executor(step)
        latest_result: StepResult | None = None
        for attempt in range(1, step.retry + 2):
            begin = time.perf_counter()
            completed = executor.run(
                command=step.command,
                cwd=step.cwd,
                env=step.env,
                timeout=step.timeout,
            )
            duration = time.perf_counter() - begin
            validation = StepValidator.validate(
                step,
                completed["exit_code"],
                completed["stdout"],
                completed["stderr"],
                completed["working_dir"],
                path_exists=executor.path_exists,
            )
            latest_result = StepResult(
                id=step.id,
                name=step.name,
                command=step.command,
                passed=validation.passed or step.allow_failure,
                exit_code=completed["exit_code"],
                stdout=completed["stdout"],
                stderr=completed["stderr"],
                duration_seconds=duration,
                executor=executor_name,
                target_profile=profile_name,
                attempt=attempt,
                working_dir=completed["working_dir"],
                reason=validation.reason,
            )
            if validation.passed or attempt > step.retry:
                break

        if latest_result is None:
            raise RuntimeError(f"step execution failed unexpectedly: {step.id}")
        return latest_result

    @staticmethod
    def to_dict(result: TestRunResult) -> Dict:
        return {
            "plan_name": result.plan_name,
            "passed": result.passed,
            "started_at": result.started_at,
            "finished_at": result.finished_at,
            "step_results": [asdict(item) for item in result.step_results],
        }
