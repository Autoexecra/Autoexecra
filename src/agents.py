from __future__ import annotations

import copy
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List

from src.events import EventContext, HookEvent
from src.models import RouteDecision, StepResult, TestPlan, TestRunResult
from src.skills import SkillManager
from src.test_runner import EmbeddedTestRunner


def _dedupe(items: List[str]) -> List[str]:
    seen = set()
    ordered: List[str] = []
    for item in items:
        if item and item not in seen:
            seen.add(item)
            ordered.append(item)
    return ordered


class RoutingAgent:
    def __init__(self, router, history_store):
        self.router = router
        self.history_store = history_store

    def decide(self, complexity_score: int) -> RouteDecision:
        return self.router.choose_route(
            complexity_score=complexity_score,
            has_history_failures=bool(self.history_store.summarize_failures()),
        )


class PlannerAgent:
    def __init__(self, router, skill_manager: SkillManager):
        self.router = router
        self.skill_manager = skill_manager

    def build(self, plan: TestPlan, route: RouteDecision, requested_skills: List[str], failure_summary: Dict[str, int]) -> Dict:
        skills_to_use = _dedupe(list(plan.auto_skills) + list(requested_skills))
        available_skills = self.skill_manager.list_skills()
        local_plan = [
            f"测试计划: {plan.name}",
            f"目标: {plan.target}",
            f"步骤数: {len(plan.steps)}",
            f"启用技能: {', '.join(skills_to_use) or '无'}",
            f"可用技能: {', '.join(available_skills) or '无'}",
        ]
        if failure_summary:
            local_plan.append(f"近期失败热点: {failure_summary}")

        reply = self.router.ask(
            route.planner_key,
            system_prompt="You are the planner agent for an embedded Linux functional-test system.",
            user_prompt=(
                f"Plan name: {plan.name}\n"
                f"Description: {plan.description}\n"
                f"Target: {plan.target}\n"
                f"Difficulty: {plan.difficulty}\n"
                f"Requested skills: {skills_to_use}\n"
                f"Recent failures: {failure_summary}\n"
                "请输出中文执行策略，重点包括环境检查、功能测试顺序、失败后的诊断步骤和报告关注点。"
            ),
        )
        return {
            "skills": skills_to_use,
            "text": reply.text or "\n".join(local_plan),
            "model": reply.model,
            "fallback": reply.fallback,
        }


class ValidatorAgent:
    def __init__(self, router):
        self.router = router

    def analyze_failure(self, route: RouteDecision, plan_name: str, step_result: StepResult) -> Dict:
        reply = self.router.ask(
            route.validator_key,
            system_prompt="You are a validator agent that diagnoses embedded Linux test failures.",
            user_prompt=(
                f"Plan: {plan_name}\n"
                f"Step: {step_result.id} / {step_result.name}\n"
                f"Command: {step_result.command}\n"
                f"Exit code: {step_result.exit_code}\n"
                f"Stdout: {step_result.stdout[:600]}\n"
                f"Stderr: {step_result.stderr[:600]}\n"
                f"Validation reason: {step_result.reason}\n"
                "请用中文给出失败归因、建议补充的诊断方向、以及是否应生成恢复型 skill。"
            ),
        )
        return {
            "model": reply.model,
            "summary": reply.text,
            "fallback": reply.fallback,
        }


class TesterAgent:
    def __init__(self, runner: EmbeddedTestRunner, skill_manager: SkillManager, plugin_manager, validator_agent: ValidatorAgent, config: Dict):
        self.runner = runner
        self.skill_manager = skill_manager
        self.plugin_manager = plugin_manager
        self.validator_agent = validator_agent
        self.config = config

    def execute(self, plan: TestPlan, route: RouteDecision, enabled_skills: List[str], planner_text: str) -> TestRunResult:
        started_at = datetime.now(timezone.utc).isoformat()
        step_results: List[StepResult] = []
        execution_cfg = self.config.get("execution", {})
        default_failure_skills = self.config.get("agent", {}).get("default_failure_skills", [])
        effective_steps = self.skill_manager.build_pre_steps(enabled_skills) + list(plan.steps)

        for step in effective_steps:
            self.plugin_manager.emit_event(EventContext(HookEvent.BEFORE_STEP, {"step": step, "planner_text": planner_text}))
            result = self.runner.run_step(step)
            if not result.passed:
                failure_context = EventContext(
                    HookEvent.STEP_FAILED,
                    {
                        "step": step,
                        "result": result,
                        "inject_failure_skills": [],
                    },
                )
                self.plugin_manager.emit_event(failure_context)
                failure_skill_names = _dedupe(list(step.on_failure_skills) + list(default_failure_skills) + failure_context.get("inject_failure_skills", []))
                if execution_cfg.get("auto_collect_diagnostics", True):
                    result.diagnostics.extend(self._run_diagnostics(failure_skill_names))
                result.diagnostics.append(self.validator_agent.analyze_failure(route, plan.name, result))
            self.plugin_manager.emit_event(EventContext(HookEvent.AFTER_STEP, {"step": step, "result": result}))
            step_results.append(result)
            if execution_cfg.get("stop_on_failure", False) and not result.passed and not step.allow_failure:
                break

        finished_at = datetime.now(timezone.utc).isoformat()
        return TestRunResult(
            plan_name=plan.name,
            passed=all(item.passed for item in step_results),
            started_at=started_at,
            finished_at=finished_at,
            step_results=step_results,
        )

    def _run_diagnostics(self, skill_names: List[str]) -> List[Dict]:
        diagnostics: List[Dict] = []
        for step in self.skill_manager.build_failure_steps(skill_names):
            result = self.runner.run_step(step)
            diagnostics.append(
                {
                    "type": "diagnostic_step",
                    "step_id": step.id,
                    "name": step.name,
                    "passed": result.passed,
                    "stdout": result.stdout[:600],
                    "stderr": result.stderr[:600],
                    "reason": result.reason,
                }
            )
        return diagnostics


class ReporterAgent:
    def __init__(self, router):
        self.router = router

    def summarize(self, route: RouteDecision, plan: TestPlan, test_result: TestRunResult, planner_text: str) -> Dict:
        failed_steps = [item.id for item in test_result.step_results if not item.passed]
        reply = self.router.ask(
            route.reporter_key,
            system_prompt="You are the reporter agent for an embedded Linux QA system.",
            user_prompt=(
                f"Plan: {plan.name}\n"
                f"Target: {plan.target}\n"
                f"Passed: {test_result.passed}\n"
                f"Failed steps: {failed_steps}\n"
                f"Planner strategy: {planner_text}\n"
                "请输出中文总结，包括总体结论、关键问题、后续建议和可沉淀 skill 的方向。"
            ),
        )
        return {
            "text": reply.text,
            "model": reply.model,
            "fallback": reply.fallback,
        }


class SkillGeneratorAgent:
    def __init__(self, router, skill_manager: SkillManager):
        self.router = router
        self.skill_manager = skill_manager

    def generate(self, route: RouteDecision, run_id: str, plan: TestPlan, test_result: TestRunResult) -> Dict:
        failed_steps = [item for item in test_result.step_results if not item.passed]
        reply = self.router.ask(
            route.skill_key,
            system_prompt="You are a skill generator agent for embedded Linux test automation.",
            user_prompt=(
                f"Plan: {plan.name}\n"
                f"Failed steps: {[item.id for item in failed_steps]}\n"
                "请输出中文，说明应该生成什么样的复用 skill 来提升下一轮测试成功率。"
            ),
        )

        pre_steps = [
            {
                "id": "collect_env",
                "name": "Collect board basics",
                "command": "uname -a && cat /etc/os-release || true && df -h .",
                "timeout": 30,
                "expect": {"exit_code": 0},
            }
        ]
        if failed_steps:
            pre_steps.append(
                {
                    "id": "collect_logs",
                    "name": "Collect tail logs",
                    "command": "dmesg | tail -n 30 || true",
                    "timeout": 30,
                    "expect": {"exit_code": 0},
                }
            )

        file_name = f"generated-{run_id}.skill.json"
        file_path = self.skill_manager.write_generated_skill(
            file_name,
            {
                "name": f"generated-{plan.name}",
                "description": "Auto-generated follow-up skill for embedded diagnostics and environment capture.",
                "source_run_id": run_id,
                "llm_hint": reply.text,
                "focus_failed_steps": [item.id for item in failed_steps],
                "pre_steps": pre_steps,
            },
        )
        return {
            "path": file_path,
            "model": reply.model,
            "hint": reply.text,
            "fallback": reply.fallback,
        }


class TestStepGeneratorAgent:
    def __init__(self, router, skill_manager: SkillManager, project_root: str):
        self.router = router
        self.skill_manager = skill_manager
        self.project_root = Path(project_root).resolve()

    def generate(
        self,
        route: RouteDecision,
        task: str,
        skill_names: List[str],
        output_path: str = "",
        target: str = "embedded-linux",
        target_profile: str = "local",
    ) -> Dict:
        skills = self.skill_manager.generation_inputs(skill_names)
        if not skills:
            raise ValueError("no skills available for test-step generation")

        fallback_plan = self._fallback_plan(task, skill_names, target, target_profile, skills)
        reply = self.router.ask(
            route.skill_key,
            system_prompt="You generate strict JSON embedded Linux test plans. Return only valid JSON.",
            user_prompt=self._build_prompt(task, target, target_profile, skills, fallback_plan),
        )
        parsed = self._extract_json_object(reply.text)
        used_fallback_plan = False
        if not isinstance(parsed, dict) or not parsed.get("steps"):
            parsed = fallback_plan
            used_fallback_plan = True

        plan = self._merge_defaults(parsed, fallback_plan)
        file_path = self._resolve_output_path(output_path, plan.get("name", "generated_test_plan"))
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
        return {
            "path": str(file_path),
            "plan": plan,
            "model": reply.model,
            "fallback": reply.fallback or used_fallback_plan,
            "skills": skill_names,
            "route_model_key": route.skill_key,
        }

    def _build_prompt(self, task: str, target: str, target_profile: str, skills: List[Dict], fallback_plan: Dict) -> str:
        skill_blocks: List[str] = []
        for skill in skills:
            skill_blocks.append(
                "\n".join(
                    [
                        f"Skill: {skill.get('name', '')}",
                        f"Description: {skill.get('description', '')}",
                        f"Format: {skill.get('format', '')}",
                        f"Instructions:\n{skill.get('instructions', '')[:1200]}",
                        f"Template:\n{json.dumps(skill.get('test_steps_template', {}), ensure_ascii=False, indent=2)[:1200]}",
                    ]
                )
            )
        return (
            f"Task: {task}\n"
            f"Target: {target}\n"
            f"Target profile: {target_profile}\n"
            f"Skills: {skill_blocks}\n"
            "Generate a JSON object with keys: name, description, target, target_profile, auto_skills, steps.\n"
            "Each step must include id, name, command, timeout, expect.\n"
            "Use executor=ssh only when the helper server should run a remote command.\n"
            f"Fallback skeleton:\n{json.dumps(fallback_plan, ensure_ascii=False, indent=2)}"
        )

    def _fallback_plan(self, task: str, skill_names: List[str], target: str, target_profile: str, skills: List[Dict]) -> Dict:
        template = {}
        for skill in skills:
            candidate = skill.get("test_steps_template", {})
            if isinstance(candidate, dict) and candidate:
                template = copy.deepcopy(candidate)
                break
        if not template:
            template = {
                "name": self._slug(task or "generated-test-plan"),
                "description": task,
                "target": target,
                "target_profile": target_profile,
                "auto_skills": skill_names,
                "steps": [
                    {
                        "id": "env_01",
                        "name": "Capture kernel",
                        "command": "uname -a",
                        "timeout": 20,
                        "expect": {"exit_code": 0},
                    }
                ],
            }
        template.setdefault("name", self._slug(task or "generated-test-plan"))
        template.setdefault("description", task)
        template.setdefault("target", target)
        template.setdefault("target_profile", target_profile)
        template.setdefault("auto_skills", skill_names)
        if not template.get("steps"):
            template["steps"] = [
                {
                    "id": "env_01",
                    "name": "Capture kernel",
                    "command": "uname -a",
                    "timeout": 20,
                    "expect": {"exit_code": 0},
                }
            ]
        return template

    def _resolve_output_path(self, output_path: str, plan_name: str) -> Path:
        if output_path:
            candidate = Path(output_path)
            if not candidate.is_absolute():
                candidate = self.project_root / candidate
            return candidate.resolve()
        return (self.project_root / "runtime" / f"{self._slug(plan_name)}.json").resolve()

    @staticmethod
    def _extract_json_object(text: str):
        payload = text.strip()
        if payload.startswith("```"):
            payload = re.sub(r"^```(?:json)?\s*", "", payload)
            payload = re.sub(r"\s*```$", "", payload)
        try:
            return json.loads(payload)
        except json.JSONDecodeError:
            return None

    @staticmethod
    def _merge_defaults(candidate: Dict, fallback_plan: Dict) -> Dict:
        merged = copy.deepcopy(fallback_plan)
        for key, value in candidate.items():
            merged[key] = value
        merged.setdefault("steps", fallback_plan.get("steps", []))
        merged.setdefault("auto_skills", fallback_plan.get("auto_skills", []))
        return merged

    @staticmethod
    def _slug(value: str) -> str:
        normalized = re.sub(r"[^a-zA-Z0-9]+", "-", value).strip("-").lower()
        return normalized or "generated-test-plan"