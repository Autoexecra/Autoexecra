from __future__ import annotations

from collections import Counter
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from src.agents import PlannerAgent, ReporterAgent, RoutingAgent, SkillGeneratorAgent, TesterAgent, TestStepGeneratorAgent, ValidatorAgent
from src.events import EventContext, HookEvent
from src.history import HistoryStore
from src.llm_router import LLMRouter
from src.models import OrchestratorResult, RouteDecision, StepExpect, SuiteCase, SuiteRunResult, TestStep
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
        suite_file = self._resolve_path(suite_path)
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

    def save_case(self, suite_path: str, case_payload: Dict[str, Any], overwrite: bool = False) -> Dict[str, Any]:
        suite_file = self._resolve_path(suite_path)
        if not suite_file.exists():
            raise ValueError(f"suite not found: {suite_path}")

        payload = json.loads(suite_file.read_text(encoding="utf-8"))
        raw_cases = payload.get("cases", [])
        if not isinstance(raw_cases, list):
            raise ValueError("suite cases must be a list")

        case_id = str(case_payload.get("id", "")).strip()
        test_steps = str(case_payload.get("test_steps", "")).strip()
        task = str(case_payload.get("task", "")).strip()
        description = str(case_payload.get("description", "")).strip()
        skills = case_payload.get("skills", [])
        if isinstance(skills, str):
            skills = [item.strip() for item in skills.split(",") if item.strip()]
        skills = [str(item).strip() for item in skills if str(item).strip()]
        expected_success = bool(case_payload.get("expected_success", True))

        if not case_id:
            raise ValueError("case id is required")
        if not test_steps:
            raise ValueError("test_steps is required")

        normalized_case = {
            "id": case_id,
            "test_steps": test_steps,
            "task": task,
            "skills": skills,
            "expected_success": expected_success,
            "description": description,
        }

        existing_index = next((index for index, item in enumerate(raw_cases) if str(item.get("id", "")).strip() == case_id), None)
        if existing_index is not None and not overwrite:
            raise ValueError(f"case already exists: {case_id}")

        action = "updated" if existing_index is not None else "created"
        if existing_index is not None:
            raw_cases[existing_index] = normalized_case
        else:
            raw_cases.append(normalized_case)

        payload["cases"] = raw_cases
        payload.setdefault("name", suite_file.stem)
        suite_file.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        test_steps_file = self._resolve_path(test_steps)
        return {
            "action": action,
            "suite": str(payload.get("name", suite_file.stem)),
            "path": self._display_path(suite_file),
            "case": normalized_case,
            "case_count": len(raw_cases),
            "test_steps_exists": test_steps_file.exists(),
            "skill_count": len(skills),
        }

    def manual_results(self, results_path: str = "") -> Dict[str, Any]:
        results_file = self._resolve_path(results_path) if results_path else (self.reports_dir / "manual-50-case-results.json").resolve()
        summary_file = results_file.with_name("manual-50-case-summary.md")
        if not results_file.exists():
            return {"exists": False, "results_path": str(results_file), "summary_path": str(summary_file)}

        try:
            payload = json.loads(results_file.read_text(encoding="utf-8"))
        except Exception as exc:
            return {"exists": True, "error": str(exc), "results_path": str(results_file), "summary_path": str(summary_file)}

        if not isinstance(payload, list):
            return {
                "exists": True,
                "error": "manual results payload must be a list",
                "results_path": str(results_file),
                "summary_path": str(summary_file),
            }

        matched = 0
        failed_cases: list[dict] = []
        for item in payload:
            if item.get("matched_expectation"):
                matched += 1
            else:
                failed_cases.append(item)
        return {
            "exists": True,
            "results_path": str(results_file),
            "summary_path": str(summary_file),
            "total": len(payload),
            "matched": matched,
            "failed": len(payload) - matched,
            "items": payload[:50],
            "unmatched": failed_cases,
        }

    def summarize_manual_results_to_skill(
        self,
        name: str,
        case_ids: Optional[List[str]] = None,
        description: str = "",
        results_path: str = "",
        overwrite: bool = False,
    ) -> Dict[str, Any]:
        skill_id = self._slug(name or "manual-summary")
        results_file, entries = self._manual_result_entries(results_path)
        if case_ids:
            wanted = {item.strip() for item in case_ids if item.strip()}
            selected = [entry for entry in entries if entry["case_id"] in wanted]
            missing = sorted(wanted - {entry["case_id"] for entry in selected})
            if missing:
                raise ValueError(f"manual result case ids not found: {', '.join(missing)}")
        else:
            selected = entries

        if not selected:
            raise ValueError("no manual results available for skill generation")

        passed_commands: Counter[str] = Counter()
        failed_commands: Counter[str] = Counter()
        command_examples: Dict[str, Dict[str, Any]] = {}
        failure_examples: Dict[str, Dict[str, Any]] = {}
        skill_counts: Counter[str] = Counter()
        target_profiles: Counter[str] = Counter()
        matched = 0
        unmatched_cases: list[str] = []

        for entry in selected:
            skill_counts.update(entry.get("skills", []))
            if entry.get("matched_expectation"):
                matched += 1
            else:
                unmatched_cases.append(entry["case_id"])

            for step in entry.get("step_results", []):
                command = str(step.get("command", "")).strip()
                if not command:
                    continue
                target_profile = str(step.get("target_profile", "local")).strip() or "local"
                target_profiles[target_profile] += 1
                if step.get("passed"):
                    passed_commands[command] += 1
                    command_examples.setdefault(command, step)
                else:
                    failed_commands[command] += 1
                    failure_examples.setdefault(command, step)

        primary_target_profile = target_profiles.most_common(1)[0][0] if target_profiles else "local"
        pre_steps = self._steps_from_command_summary(passed_commands, command_examples, prefix="manual_pre", limit=8, allow_failure=False)
        failure_steps = self._steps_from_command_summary(failed_commands, failure_examples, prefix="manual_failure", limit=6, allow_failure=True)
        if not failure_steps:
            failure_steps = [
                {
                    "id": "manual_failure_01",
                    "name": "Collect dmesg tail",
                    "command": "dmesg | tail -n 50 || true",
                    "timeout": 30,
                    "target_profile": primary_target_profile,
                    "allow_failure": True,
                    "expect": {"exit_code": None},
                },
                {
                    "id": "manual_failure_02",
                    "name": "List top processes",
                    "command": "ps -ef | head -n 20 || true",
                    "timeout": 30,
                    "target_profile": primary_target_profile,
                    "allow_failure": True,
                    "expect": {"exit_code": None},
                },
            ]

        complexity_score = max(1, len(selected) // 4 + len(unmatched_cases) * 2 + min(len(passed_commands), 6))
        route = self.routing_agent.decide(complexity_score)
        prompt_lines = [
            f"Selected manual cases: {[entry['case_id'] for entry in selected]}",
            f"Matched expectation: {matched}/{len(selected)}",
            f"Unmatched cases: {unmatched_cases}",
            f"Top skills: {[name for name, _ in skill_counts.most_common(8)]}",
            f"Top passing commands: {[cmd for cmd, _ in passed_commands.most_common(8)]}",
            f"Top failing commands: {[cmd for cmd, _ in failed_commands.most_common(6)]}",
        ]
        reply = self.router.ask(
            route.skill_key,
            system_prompt="You are a skill generator agent for embedded Linux manual regression summarization.",
            user_prompt="\n".join(prompt_lines) + "\n请输出中文，说明该沉淀成什么可复用 skill，以及下一轮如何复测。",
        )

        template_steps = pre_steps[:2] if pre_steps else [
            {
                "id": "env_01",
                "name": "Capture kernel",
                "command": "uname -a",
                "timeout": 20,
                "expect": {"exit_code": 0},
            }
        ]
        skill_payload = {
            "name": skill_id,
            "title": str(name).strip() or skill_id,
            "description": description.strip() or f"Generated from {len(selected)} manual regression cases.",
            "source_manual_results": self._display_path(results_file),
            "selected_cases": [entry["case_id"] for entry in selected],
            "matched_cases": matched,
            "unmatched_cases": unmatched_cases,
            "llm_hint": reply.text,
            "top_skills": [skill_name for skill_name, _ in skill_counts.most_common(8)],
            "pre_steps": pre_steps,
            "failure_steps": failure_steps,
            "test_steps_template": {
                "name": f"{skill_id}-plan",
                "description": description.strip() or f"Manual regression summary plan for {skill_id}",
                "target": "embedded-linux",
                "target_profile": primary_target_profile,
                "auto_skills": [skill_id],
                "steps": template_steps,
            },
        }

        file_name = f"{skill_id}.skill.json"
        skill_file = self.skills_dir / file_name
        if skill_file.exists() and not overwrite:
            raise ValueError(f"skill already exists: {skill_id}")

        file_path = self.skills.write_generated_skill(file_name, skill_payload)
        return {
            "skill_id": skill_id,
            "display_name": str(name).strip() or skill_id,
            "path": file_path,
            "case_count": len(selected),
            "matched": matched,
            "unmatched": len(selected) - matched,
            "selected_cases": [entry["case_id"] for entry in selected],
            "model": reply.model,
            "fallback": reply.fallback,
            "route_model_key": route.skill_key,
            "route_reason": route.reason,
            "hint": reply.text,
            "preview": skill_payload,
        }

    def run_shell_command(
        self,
        command: str,
        cwd: str = "",
        target_profile: str = "local",
        timeout: int = 30,
        env: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        command_text = str(command).strip()
        if not command_text:
            raise ValueError("command is required")

        env_payload = {str(key): str(value) for key, value in (env or {}).items()}
        step = TestStep(
            id="web_terminal_01",
            name="Web terminal command",
            command=command_text,
            target_profile=str(target_profile).strip() or "local",
            timeout=max(1, int(timeout)),
            cwd=str(cwd).strip(),
            env=env_payload,
            allow_failure=True,
            expect=StepExpect(exit_code=None),
        )
        result = self.runner.run_step(step)
        payload = dict(result.__dict__)
        payload["success"] = result.exit_code == 0
        payload["env"] = env_payload
        return payload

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

    def _resolve_path(self, path: str) -> Path:
        candidate = Path(path)
        if not candidate.is_absolute():
            candidate = self.project_root / candidate
        return candidate.resolve()

    def _display_path(self, path: Path) -> str:
        resolved = path.resolve()
        if resolved == self.project_root:
            return "."
        if self.project_root in resolved.parents:
            return str(resolved.relative_to(self.project_root))
        return str(resolved)

    def _manual_result_entries(self, results_path: str = "") -> tuple[Path, List[Dict[str, Any]]]:
        results_file = self._resolve_path(results_path) if results_path else (self.reports_dir / "manual-50-case-results.json").resolve()
        if not results_file.exists():
            raise ValueError(f"manual results not found: {results_file}")
        payload = json.loads(results_file.read_text(encoding="utf-8"))
        if not isinstance(payload, list):
            raise ValueError("manual results payload must be a list")

        entries: List[Dict[str, Any]] = []
        for index, item in enumerate(payload, start=1):
            if not isinstance(item, dict):
                continue
            stdout_text = str(item.get("stdout", ""))
            parsed_stdout: Dict[str, Any] = {}
            if stdout_text.strip():
                try:
                    candidate = json.loads(stdout_text)
                    if isinstance(candidate, dict):
                        parsed_stdout = candidate
                except Exception:
                    parsed_stdout = {}

            case = parsed_stdout.get("case", {}) if isinstance(parsed_stdout.get("case", {}), dict) else {}
            result = parsed_stdout.get("result", {}) if isinstance(parsed_stdout.get("result", {}), dict) else {}
            raw = result.get("raw", {}) if isinstance(result.get("raw", {}), dict) else {}
            test_result = raw.get("test_result", {}) if isinstance(raw.get("test_result", {}), dict) else {}
            step_results = test_result.get("step_results", []) if isinstance(test_result.get("step_results", []), list) else []
            entries.append(
                {
                    "index": index,
                    "case_id": str(item.get("case_id") or case.get("id") or f"manual_{index}"),
                    "matched_expectation": bool(item.get("matched_expectation")),
                    "actual_success": item.get("actual_success"),
                    "report_file": str(item.get("report_file") or result.get("report_file") or ""),
                    "task": str(case.get("task", "")),
                    "description": str(case.get("description", "")),
                    "skills": [str(name) for name in case.get("skills", [])],
                    "test_steps": str(case.get("test_steps", "")),
                    "case": case,
                    "result": result,
                    "step_results": [step for step in step_results if isinstance(step, dict)],
                    "stdout": stdout_text,
                    "stderr": str(item.get("stderr", "")),
                }
            )
        return results_file, entries

    def _steps_from_command_summary(
        self,
        commands: Counter[str],
        examples: Dict[str, Dict[str, Any]],
        prefix: str,
        limit: int,
        allow_failure: bool,
    ) -> List[Dict[str, Any]]:
        steps: List[Dict[str, Any]] = []
        for index, (command, count) in enumerate(commands.most_common(limit), start=1):
            example = examples.get(command, {})
            step: Dict[str, Any] = {
                "id": f"{prefix}_{index:02d}",
                "name": f"{str(example.get('name', 'Captured command')).strip() or 'Captured command'} x{count}",
                "command": command,
                "timeout": max(5, int(example.get("timeout", 30) or 30)),
                "target_profile": str(example.get("target_profile", "local")).strip() or "local",
                "expect": {"exit_code": None if allow_failure else 0},
            }
            executor = str(example.get("executor", "")).strip()
            if executor:
                step["executor"] = executor
            if allow_failure:
                step["allow_failure"] = True
            steps.append(step)
        return steps

    @staticmethod
    def _slug(value: str) -> str:
        text = str(value).strip().lower()
        if not text:
            return f"manual-summary-{uuid.uuid4().hex[:6]}"
        pieces: list[str] = []
        pending_dash = False
        for char in text:
            if char.isascii() and (char.isalnum() or char in {"_", "-"}):
                if pending_dash and pieces and pieces[-1] != "-":
                    pieces.append("-")
                pieces.append(char)
                pending_dash = False
            elif char in {" ", "/", "\\", ":", "."}:
                pending_dash = True
        slug = "".join(pieces).strip("-_")
        return slug or f"manual-summary-{uuid.uuid4().hex[:6]}"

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
