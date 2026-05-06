from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class StepExpect:
    contains: str = ""
    not_contains: str = ""
    regex: str = ""
    stderr_contains: str = ""
    file_exists: str = ""
    exit_code: Optional[int] = 0


@dataclass
class TestStep:
    id: str
    name: str
    command: str
    executor: str = ""
    target_profile: str = ""
    timeout: int = 30
    cwd: str = ""
    env: Dict[str, str] = field(default_factory=dict)
    retry: int = 0
    allow_failure: bool = False
    tags: List[str] = field(default_factory=list)
    on_failure_skills: List[str] = field(default_factory=list)
    expect: StepExpect = field(default_factory=StepExpect)


@dataclass
class TestPlan:
    name: str
    difficulty: str
    target: str
    steps: List[TestStep]
    description: str = ""
    executor: str = ""
    target_profile: str = "local"
    auto_skills: List[str] = field(default_factory=list)


@dataclass
class StepResult:
    id: str
    name: str
    command: str
    passed: bool
    exit_code: int
    stdout: str
    stderr: str
    duration_seconds: float
    executor: str = "local"
    target_profile: str = "local"
    attempt: int = 1
    working_dir: str = ""
    diagnostics: List[Dict[str, Any]] = field(default_factory=list)
    reason: str = ""


@dataclass
class TestRunResult:
    plan_name: str
    passed: bool
    started_at: str
    finished_at: str
    step_results: List[StepResult]


@dataclass
class ValidationResult:
    passed: bool
    reason: str = ""


@dataclass
class LLMReply:
    text: str
    model: str
    provider: str
    fallback: bool
    error: str = ""


@dataclass
class RouteDecision:
    planner_key: str
    tester_key: str
    validator_key: str
    reporter_key: str
    skill_key: str
    reason: str


@dataclass
class ModelProbeResult:
    key: str
    ok: bool
    reachable: bool
    model: str
    provider: str
    reason: str


@dataclass
class SuiteCase:
    id: str
    test_steps: str
    task: str = ""
    skills: List[str] = field(default_factory=list)
    expected_success: bool = True
    description: str = ""


@dataclass
class SuiteRunResult:
    name: str
    passed: bool
    report_file: str
    cases: List[Dict[str, Any]] = field(default_factory=list)


@dataclass
class OrchestratorResult:
    success: bool
    planner_model: str
    tester_model: str
    reporter_model: str
    report_file: str
    generated_skill_file: str
    summary: str
    validator_model: str = ""
    skill_model: str = ""
    raw: Dict[str, Any] = field(default_factory=dict)
