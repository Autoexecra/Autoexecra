from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

from src.agents import PlannerAgent, ReporterAgent, RoutingAgent, SkillGeneratorAgent, TesterAgent, TestStepGeneratorAgent, ValidatorAgent
from src.events import EventContext, HookEvent
from src.history import HistoryStore
from src.llm_router import LLMRouter
from src.models import OrchestratorResult, RouteDecision, SuiteCase, SuiteRunResult
from src.plugin_manager import PluginManager
from src.skills import SkillManager
from src.test_runner import EmbeddedTestRunner, TestStepLoader


class EmbeddedAgentOrchestrator:
    def __init__(self, config: Dict, project_root: str):
        self.config = config
        self.project_root = Path(project_root).resolve()

        agent_cfg = config.get("agent", {})
        workspace = (self.project_root / agent_cfg.get("workspace", "runtime")).resolve()
        workspace.mkdir(parents=True, exist_ok=True)

        self.skills_dir = (self.project_root / agent_cfg.get("skills_dir", "skills")).resolve()
        self.reports_dir = (self.project_root / agent_cfg.get("reports_dir", "reports")).resolve()
        self.catalogs_dir = (self.project_root / agent_cfg.get("catalogs_dir", "catalogs")).resolve()
        self.plugins_dir = (self.project_root / agent_cfg.get("plugins_dir", "plugins")).resolve()
        self.skills = SkillManager(str(self.skills_dir), config=config)
        self.history = HistoryStore(str(self.reports_dir), history_limit=int(agent_cfg.get("history_limit", 20)))
        self.router = LLMRouter(config)
        self.runner = EmbeddedTestRunner(str(self.project_root), config=config)
        self.plugins = PluginManager(str(self.plugins_dir), config=config)
        self.plugins.load_plugins()

        self.routing_agent = RoutingAgent(self.router, self.history)
        self.planner_agent = PlannerAgent(self.router, self.skills)
        self.validator_agent = ValidatorAgent(self.router)
        self.tester_agent = TesterAgent(self.runner, self.skills, self.plugins, self.validator_agent, config)
        self.reporter_agent = ReporterAgent(self.router)
        self.skill_agent = SkillGeneratorAgent(self.router, self.skills)
        self.test_step_generator_agent = TestStepGeneratorAgent(self.router, self.skills, str(self.project_root))

    def run(self, test_steps_path: str, task: str = "", use_skills: Optional[List[str]] = None) -> OrchestratorResult:
        use_skills = use_skills or []
        plan, complexity_score = TestStepLoader.load(test_steps_path)
        failure_summary = self.history.summarize_failures()

        self.plugins.emit_event(EventContext(HookEvent.BEFORE_ROUTE, {"plan": plan, "task": task, "complexity_score": complexity_score}))
        route = self.routing_agent.decide(complexity_score)
        self.plugins.emit_event(EventContext(HookEvent.AFTER_ROUTE, {"plan": plan, "task": task, "route": route}))

        self.plugins.emit_event(EventContext(HookEvent.BEFORE_PLAN, {"plan": plan, "task": task, "route": route}))
        planner_bundle = self.planner_agent.build(plan, route, use_skills, failure_summary)
        self.plugins.emit_event(EventContext(HookEvent.AFTER_PLAN, {"plan": plan, "planner": planner_bundle}))

        test_result = self.tester_agent.execute(plan, route, planner_bundle["skills"], planner_bundle["text"])
        failed_steps = [item.id for item in test_result.step_results if not item.passed]

        self.plugins.emit_event(EventContext(HookEvent.BEFORE_REPORT, {"plan": plan, "result": test_result}))
        reporter_bundle = self.reporter_agent.summarize(route, plan, test_result, planner_bundle["text"])
        self.plugins.emit_event(EventContext(HookEvent.AFTER_REPORT, {"plan": plan, "reporter": reporter_bundle}))

        run_id = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S") + f"-{uuid.uuid4().hex[:6]}"
        self.plugins.emit_event(EventContext(HookEvent.BEFORE_SKILL_GENERATION, {"plan": plan, "result": test_result}))
        generated_skill = self.skill_agent.generate(route, run_id, plan, test_result)
        self.plugins.emit_event(EventContext(HookEvent.AFTER_SKILL_GENERATION, {"plan": plan, "skill": generated_skill}))
        generated_skill_file = generated_skill["path"]
        report_file = self._write_report_markdown(
            run_id=run_id,
            task=task,
            plan=plan,
            route=route,
            enabled_skills=planner_bundle["skills"],
            planner_text=planner_bundle["text"],
            reporter_text=reporter_bundle["text"],
            fallback_info={
                "planner": planner_bundle["fallback"],
                "reporter": reporter_bundle["fallback"],
                "skill": generated_skill["fallback"],
            },
            test_result=test_result,
        )

        self.history.save_run_metadata(
            {
                "run_id": run_id,
                "task": task,
                "plan_name": plan.name,
                "passed": test_result.passed,
                "failed_steps": failed_steps,
                "planner_model": planner_bundle["model"],
                "tester_model": self._model_name(route.tester_key),
                "validator_model": self._model_name(route.validator_key),
                "reporter_model": reporter_bundle["model"],
                "skill_model": generated_skill["model"],
                "planner_fallback": planner_bundle["fallback"],
                "reporter_fallback": reporter_bundle["fallback"],
                "skill_fallback": generated_skill["fallback"],
                "route_reason": route.reason,
                "skills": planner_bundle["skills"],
                "report_file": report_file,
                "generated_skill_file": generated_skill_file,
            }
        )

        return OrchestratorResult(
            success=test_result.passed,
            planner_model=planner_bundle["model"],
            tester_model=self._model_name(route.tester_key),
            reporter_model=reporter_bundle["model"],
            report_file=report_file,
            generated_skill_file=generated_skill_file,
            summary=reporter_bundle["text"],
            validator_model=self._model_name(route.validator_key),
            skill_model=generated_skill["model"],
            raw={
                "route": route.__dict__,
                "planner": planner_bundle["text"],
                "skills": planner_bundle["skills"],
                "fallbacks": {
                    "planner": planner_bundle["fallback"],
                    "reporter": reporter_bundle["fallback"],
                    "skill": generated_skill["fallback"],
                },
                "test_result": EmbeddedTestRunner.to_dict(test_result),
                "generated_skill_hint": generated_skill["hint"],
            },
        )

    def run_suite(self, suite_path: str) -> SuiteRunResult:
        suite_name, cases = self.list_cases(suite_path)
        self.plugins.emit_event(EventContext(HookEvent.BEFORE_SUITE, {"name": suite_name, "cases": cases}))

        case_results: List[Dict] = []
        passed = True
        for case in cases:
            result = self.run(case.test_steps, task=case.task, use_skills=case.skills)
            matched_expectation = result.success == case.expected_success
            passed = passed and matched_expectation
            case_results.append(
                {
                    "id": case.id,
                    "description": case.description,
                    "expected_success": case.expected_success,
                    "actual_success": result.success,
                    "matched_expectation": matched_expectation,
                    "report_file": result.report_file,
                    "generated_skill_file": result.generated_skill_file,
                }
            )

        suite_report = self._write_suite_report(suite_name, case_results, passed)
        self.plugins.emit_event(EventContext(HookEvent.AFTER_SUITE, {"name": suite_name, "cases": case_results, "passed": passed}))
        return SuiteRunResult(name=suite_name, passed=passed, report_file=suite_report, cases=case_results)

    def probe_models(self) -> List[Dict]:
        return [probe.__dict__ for probe in self.router.probe_all_models()]

    def list_models(self) -> List[Dict]:
        return self.router.list_models()

    def list_targets(self) -> List[Dict]:
        entries = dict(self.config.get("targets", {}).get("entries", {}))
        if "local" not in entries:
            entries["local"] = {"type": "local", "enabled": True, "workspace": "."}
        results: List[Dict] = []
        for name, payload in sorted(entries.items()):
            results.append(
                {
                    "name": name,
                    "type": payload.get("type", "local"),
                    "enabled": bool(payload.get("enabled", True)),
                    "host": payload.get("host", ""),
                    "port": int(payload.get("port", 22)) if str(payload.get("type", "local")) == "ssh" else 0,
                    "username": payload.get("username", ""),
                    "workspace": payload.get("workspace", ""),
                    "ssh_command": payload.get("ssh_command", "ssh") if str(payload.get("type", "local")) == "ssh" else "",
                }
            )
        return results

    def list_skills(self, detailed: bool = True) -> List:
        return self.skills.list_skills(detailed=detailed)

    def list_plugins(self) -> List[Dict]:
        return self.plugins.list_plugins()

    def list_cases(self, suite_path: str) -> tuple[str, List[SuiteCase]]:
        suite_file = Path(suite_path)
        if not suite_file.is_absolute():
            suite_file = (self.project_root / suite_file).resolve()
        payload = json.loads(suite_file.read_text(encoding="utf-8"))
        suite_name = str(payload.get("name", suite_file.stem))
        cases = [
            SuiteCase(
                id=str(item.get("id", f"case_{index}")),
                test_steps=str(item.get("test_steps", "")),
                task=str(item.get("task", "")),
                skills=[str(name) for name in item.get("skills", [])],
                expected_success=bool(item.get("expected_success", True)),
                description=str(item.get("description", "")),
            )
            for index, item in enumerate(payload.get("cases", []), start=1)
        ]
        return suite_name, cases

    def run_case(self, suite_path: str, case_id: str) -> Dict:
        suite_name, cases = self.list_cases(suite_path)
        for case in cases:
            if case.id == case_id:
                result = self.run(case.test_steps, task=case.task, use_skills=case.skills)
                return {
                    "suite": suite_name,
                    "case": case.__dict__,
                    "result": result.__dict__,
                    "matched_expectation": result.success == case.expected_success,
                }
        raise ValueError(f"case not found: {case_id}")

    def generate_test_steps(
        self,
        task: str,
        skills: List[str],
        output_path: str = "",
        target: str = "embedded-linux",
        target_profile: str = "local",
    ) -> Dict:
        complexity_score = max(1, len(skills) * 2 + len(task) // 40 + (3 if target_profile != "local" else 0))
        route = self.routing_agent.decide(complexity_score)
        result = self.test_step_generator_agent.generate(
            route=route,
            task=task,
            skill_names=skills,
            output_path=output_path,
            target=target,
            target_profile=target_profile,
        )
        result["route_reason"] = route.reason
        return result

    def chat(self, message: str, history: Optional[List[Dict]] = None) -> Dict:
        history = history or []
        cleaned_history: List[Dict[str, str]] = []
        for item in history[-8:]:
            if not isinstance(item, dict):
                continue
            role = str(item.get("role", "")).strip().lower()
            content = str(item.get("content", "")).strip()
            if role in {"user", "assistant"} and content:
                cleaned_history.append({"role": role, "content": content[:1200]})

        enabled_skills = [name for name, payload in self.config.get("skills", {}).get("entries", {}).items() if payload.get("enabled", True)]
        enabled_targets = [item["name"] for item in self.list_targets() if item.get("enabled")]
        suite_name = ""
        recent_case_ids: List[str] = []
        default_suite = self.catalogs_dir / "embedded_regression_suite.json"
        if default_suite.exists():
            suite_name, cases = self.list_cases(str(default_suite))
            recent_case_ids = [case.id for case in cases[:8]]

        complexity_score = max(1, len(message) // 80 + len(cleaned_history) + (2 if any(token in message.lower() for token in ["test", "case", "skill", "config", "测试", "配置", "故障", "诊断"]) else 0))
        route = self.routing_agent.decide(complexity_score)
        role_key = route.planner_key
        lowered = message.lower()
        if any(token in lowered for token in ["失败", "error", "诊断", "排查", "debug"]):
            role_key = route.validator_key
        elif any(token in lowered for token in ["报告", "summary", "总结"]):
            role_key = route.reporter_key
        elif any(token in lowered for token in ["生成", "skill", "teststeps", "计划", "plan"]):
            role_key = route.skill_key

        transcript_lines: List[str] = []
        for item in cleaned_history:
            speaker = "User" if item["role"] == "user" else "Assistant"
            transcript_lines.append(f"{speaker}: {item['content']}")

        reply = self.router.ask(
            role_key,
            system_prompt=(
                "You are the web chat assistant for an embedded Linux multi-agent QA system. "
                "Reply in concise Chinese. Prefer actionable testing, configuration, diagnosis, and execution guidance. "
                "When relevant, mention concrete commands, suite case ids, skills, or web actions."
            ),
            user_prompt=(
                f"Current user message: {message}\n"
                f"Conversation:\n" + "\n".join(transcript_lines) + "\n"
                f"Enabled skills: {enabled_skills}\n"
                f"Enabled targets: {enabled_targets}\n"
                f"Recent failure summary: {self.history.summarize_failures()}\n"
                f"Default suite: {suite_name}\n"
                f"Example case ids: {recent_case_ids}\n"
                "Answer as the embedded test agent assistant. If the user asks how to run something, suggest the exact case id, teststeps path, or config section when possible."
            ),
        )
        return {
            "message": reply.text,
            "model": reply.model,
            "provider": reply.provider,
            "fallback": reply.fallback,
            "route_model_key": role_key,
            "route_reason": route.reason,
            "enabled_skills": enabled_skills,
            "enabled_targets": enabled_targets,
            "default_suite": suite_name,
            "suggested_cases": recent_case_ids,
        }

    def _write_report_markdown(self, run_id: str, task: str, plan, route: RouteDecision, enabled_skills: List[str], planner_text: str, reporter_text: str, fallback_info: Dict[str, bool], test_result) -> str:
        self.reports_dir.mkdir(parents=True, exist_ok=True)
        report_path = self.reports_dir / f"{run_id}.md"

        lines = [
            f"# Embedded Test Report - {run_id}",
            "",
            f"- Task: {task or 'N/A'}",
            f"- Plan: {plan.name}",
            f"- Target: {plan.target}",
            f"- Passed: {test_result.passed}",
            f"- Started: {test_result.started_at}",
            f"- Finished: {test_result.finished_at}",
            f"- Enabled Skills: {', '.join(enabled_skills) or 'None'}",
            f"- Route Reason: {route.reason}",
            f"- Fallbacks: planner={fallback_info.get('planner', False)}, reporter={fallback_info.get('reporter', False)}, skill={fallback_info.get('skill', False)}",
            "",
            "## Route",
            f"- Planner: {self._model_name(route.planner_key)}",
            f"- Tester: {self._model_name(route.tester_key)}",
            f"- Validator: {self._model_name(route.validator_key)}",
            f"- Reporter: {self._model_name(route.reporter_key)}",
            f"- Skill Generator: {self._model_name(route.skill_key)}",
            "",
            "## Planner Strategy",
            planner_text,
            "",
            "## Step Results",
            "",
            "| Step ID | Name | Passed | Exit Code | Attempt | Duration(s) | Reason |",
            "|---|---|---|---:|---:|---:|---|",
        ]
        for item in test_result.step_results:
            reason = item.reason.replace("|", "\\|") if item.reason else ""
            lines.append(
                f"| {item.id} | {item.name} | {item.passed} | {item.exit_code} | {item.attempt} | {item.duration_seconds:.3f} | {reason} |"
            )
            for diagnostic in item.diagnostics:
                lines.append("")
                lines.append(f"### Diagnostics for {item.id}")
                lines.append("```json")
                lines.append(json.dumps(diagnostic, ensure_ascii=False, indent=2))
                lines.append("```")

        lines.extend([
            "",
            "## Reporter Summary",
            reporter_text,
            "",
        ])
        report_path.write_text("\n".join(lines), encoding="utf-8")
        return str(report_path)

    def _write_suite_report(self, suite_name: str, case_results: List[Dict], passed: bool) -> str:
        self.reports_dir.mkdir(parents=True, exist_ok=True)
        report_path = self.reports_dir / f"suite-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}.md"
        lines = [
            f"# Embedded Regression Suite - {suite_name}",
            "",
            f"- Passed: {passed}",
            "",
            "| Case ID | Expected | Actual | Match | Report |",
            "|---|---|---|---|---|",
        ]
        for item in case_results:
            lines.append(
                f"| {item['id']} | {item['expected_success']} | {item['actual_success']} | {item['matched_expectation']} | {item['report_file']} |"
            )
        report_path.write_text("\n".join(lines), encoding="utf-8")
        return str(report_path)

    def _model_name(self, model_key: str) -> str:
        return self.config.get("providers", {}).get(model_key, {}).get("model", model_key)
