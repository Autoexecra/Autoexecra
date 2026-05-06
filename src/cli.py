from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from typing import Any, Dict

from src.config import get_config_value, load_config, load_raw_config, parse_config_value, sanitize_config, save_raw_config, set_config_value
from src.orchestrator import EmbeddedAgentOrchestrator
from src.test_runner import TestStepLoader
from src.web import run_web_server


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Embedded Linux test-first multi-agent")
    parser.add_argument("--config", default="config.json", help="config path")

    sub = parser.add_subparsers(dest="command")

    run_parser = sub.add_parser("run", help="run one test plan")
    run_parser.add_argument("--test-steps", required=True, help="path to test steps json")
    run_parser.add_argument("--task", default="", help="task description")
    run_parser.add_argument("--skills", default="", help="comma-separated skills")

    val_parser = sub.add_parser("validate-steps", help="validate test steps json")
    val_parser.add_argument("--test-steps", required=True, help="path to test steps json")

    suite_parser = sub.add_parser("run-suite", help="run a regression suite catalog")
    suite_parser.add_argument("--suite", required=True, help="path to suite json")

    generate_parser = sub.add_parser("generate-test-steps", help="generate a test steps json from one or more skills")
    generate_parser.add_argument("--skills", required=True, help="comma-separated skill names")
    generate_parser.add_argument("--task", default="", help="task description")
    generate_parser.add_argument("--output", default="", help="output json path")
    generate_parser.add_argument("--target", default="embedded-linux", help="logical target description")
    generate_parser.add_argument("--target-profile", default="local", help="target profile name")

    case_list_parser = sub.add_parser("list-cases", help="list cases in a suite catalog")
    case_list_parser.add_argument("--suite", required=True, help="path to suite json")

    case_run_parser = sub.add_parser("run-case", help="run one case from a suite catalog")
    case_run_parser.add_argument("--suite", required=True, help="path to suite json")
    case_run_parser.add_argument("--case", required=True, dest="case_id", help="case id")

    sub.add_parser("probe-models", help="probe configured models")
    sub.add_parser("list-models", help="list configured model providers")
    sub.add_parser("list-plugins", help="list available plugins")
    sub.add_parser("list-targets", help="list configured execution targets")

    list_skills_parser = sub.add_parser("list-skills", help="list available skills")
    list_skills_parser.add_argument("--details", action="store_true", help="show skill metadata")

    enable_skill_parser = sub.add_parser("enable-skill", help="enable one skill in config")
    enable_skill_parser.add_argument("--name", required=True, help="skill name")

    disable_skill_parser = sub.add_parser("disable-skill", help="disable one skill in config")
    disable_skill_parser.add_argument("--name", required=True, help="skill name")

    config_show_parser = sub.add_parser("config-show", help="show sanitized config")
    config_show_parser.add_argument("--raw", action="store_true", help="show raw config merged only with secret redaction disabled defaults not applied")

    config_get_parser = sub.add_parser("config-get", help="read one config value")
    config_get_parser.add_argument("--key", required=True, help="dotted key path")

    config_set_parser = sub.add_parser("config-set", help="set one config value")
    config_set_parser.add_argument("--key", required=True, help="dotted key path")
    config_set_parser.add_argument("--value", required=True, help="JSON value or plain string")

    role_models_parser = sub.add_parser("set-role-models", help="set ordered model keys for one agent role")
    role_models_parser.add_argument("--role", required=True, help="planner/tester/validator/reporter/skill")
    role_models_parser.add_argument("--models", required=True, help="comma-separated provider keys")

    add_case_parser = sub.add_parser("add-case", help="create or update one suite case")
    add_case_parser.add_argument("--suite", required=True, help="path to suite json")
    add_case_parser.add_argument("--id", required=True, dest="case_id", help="case id")
    add_case_parser.add_argument("--test-steps", required=True, help="path to test steps json")
    add_case_parser.add_argument("--task", default="", help="task description")
    add_case_parser.add_argument("--skills", default="", help="comma-separated skills")
    add_case_parser.add_argument("--description", default="", help="case description")
    add_case_parser.add_argument("--expected-failure", action="store_true", help="mark the case as expected to fail")
    add_case_parser.add_argument("--overwrite", action="store_true", help="replace an existing case with the same id")

    summarize_skill_parser = sub.add_parser("summarize-manual-skill", help="generate a reusable skill from manual regression results")
    summarize_skill_parser.add_argument("--name", required=True, help="generated skill id/name")
    summarize_skill_parser.add_argument("--cases", default="", help="comma-separated manual case ids, default is all cases")
    summarize_skill_parser.add_argument("--description", default="", help="skill description")
    summarize_skill_parser.add_argument("--manual-results", default="", help="optional manual results json path")
    summarize_skill_parser.add_argument("--overwrite", action="store_true", help="replace an existing generated skill file")

    shell_parser = sub.add_parser("run-shell-command", help="run one shell command through the configured target profile")
    shell_parser.add_argument("--command", required=True, help="shell command to run")
    shell_parser.add_argument("--cwd", default="", help="working directory relative to project root or target workspace")
    shell_parser.add_argument("--target-profile", default="local", help="target profile name")
    shell_parser.add_argument("--timeout", default=30, type=int, help="command timeout in seconds")
    shell_parser.add_argument("--env", default="", help="JSON object with environment variables")

    web_parser = sub.add_parser("web", help="start web server")
    web_parser.add_argument("--host", default="0.0.0.0")
    web_parser.add_argument("--port", default=8080, type=int)

    return parser


def _orchestrator(config_path: str) -> EmbeddedAgentOrchestrator:
    config = load_config(config_path)
    return EmbeddedAgentOrchestrator(config=config, project_root=os.getcwd())


def _write_config_value(config_path: str, dotted_key: str, value) -> Dict[str, Any]:
    raw = load_raw_config(config_path)
    set_config_value(raw, dotted_key, value)
    save_raw_config(config_path, raw)
    return raw


def _run_command(args: argparse.Namespace) -> int:
    orchestrator = _orchestrator(args.config)
    skills = [item.strip() for item in args.skills.split(",") if item.strip()] if args.skills else []
    result = orchestrator.run(test_steps_path=args.test_steps, task=args.task, use_skills=skills)
    print(json.dumps(result.__dict__, ensure_ascii=False, indent=2))
    return 0 if result.success else 1


def _validate_command(args: argparse.Namespace) -> int:
    plan, score = TestStepLoader.load(args.test_steps)
    output: Dict[str, Any] = {
        "name": plan.name,
        "target": plan.target,
        "difficulty": plan.difficulty,
        "step_count": len(plan.steps),
        "complexity_score": score,
    }
    print(json.dumps(output, ensure_ascii=False, indent=2))
    return 0


def _run_suite_command(args: argparse.Namespace) -> int:
    orchestrator = _orchestrator(args.config)
    result = orchestrator.run_suite(args.suite)
    print(json.dumps(result.__dict__, ensure_ascii=False, indent=2))
    return 0 if result.passed else 1


def _generate_test_steps_command(args: argparse.Namespace) -> int:
    orchestrator = _orchestrator(args.config)
    skills = [item.strip() for item in args.skills.split(",") if item.strip()]
    result = orchestrator.generate_test_steps(
        task=args.task,
        skills=skills,
        output_path=args.output,
        target=args.target,
        target_profile=args.target_profile,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def _list_cases_command(args: argparse.Namespace) -> int:
    orchestrator = _orchestrator(args.config)
    suite_name, cases = orchestrator.list_cases(args.suite)
    print(json.dumps({"suite": suite_name, "cases": [case.__dict__ for case in cases]}, ensure_ascii=False, indent=2))
    return 0


def _run_case_command(args: argparse.Namespace) -> int:
    orchestrator = _orchestrator(args.config)
    result = orchestrator.run_case(args.suite, args.case_id)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("matched_expectation", False) else 1


def _probe_models_command(args: argparse.Namespace) -> int:
    orchestrator = _orchestrator(args.config)
    result = orchestrator.probe_models()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if any(item.get("ok") or item.get("reachable") for item in result) else 1


def _list_models_command(args: argparse.Namespace) -> int:
    orchestrator = _orchestrator(args.config)
    print(json.dumps(orchestrator.list_models(), ensure_ascii=False, indent=2))
    return 0


def _list_plugins_command(args: argparse.Namespace) -> int:
    orchestrator = _orchestrator(args.config)
    print(json.dumps(orchestrator.list_plugins(), ensure_ascii=False, indent=2))
    return 0


def _list_targets_command(args: argparse.Namespace) -> int:
    orchestrator = _orchestrator(args.config)
    print(json.dumps(orchestrator.list_targets(), ensure_ascii=False, indent=2))
    return 0


def _list_skills_command(args: argparse.Namespace) -> int:
    orchestrator = _orchestrator(args.config)
    print(json.dumps(orchestrator.list_skills(detailed=args.details), ensure_ascii=False, indent=2))
    return 0


def _enable_skill_command(args: argparse.Namespace) -> int:
    _write_config_value(args.config, f"skills.entries.{args.name}.enabled", True)
    orchestrator = _orchestrator(args.config)
    print(json.dumps(orchestrator.skills.describe_skill(args.name), ensure_ascii=False, indent=2))
    return 0


def _disable_skill_command(args: argparse.Namespace) -> int:
    _write_config_value(args.config, f"skills.entries.{args.name}.enabled", False)
    orchestrator = _orchestrator(args.config)
    print(json.dumps(orchestrator.skills.describe_skill(args.name), ensure_ascii=False, indent=2))
    return 0


def _config_show_command(args: argparse.Namespace) -> int:
    payload = load_raw_config(args.config) if args.raw else load_config(args.config)
    print(json.dumps(sanitize_config(payload), ensure_ascii=False, indent=2))
    return 0


def _config_get_command(args: argparse.Namespace) -> int:
    payload = sanitize_config(load_config(args.config))
    value = get_config_value(payload, args.key)
    print(json.dumps({"key": args.key, "value": value}, ensure_ascii=False, indent=2))
    return 0


def _config_set_command(args: argparse.Namespace) -> int:
    parsed = parse_config_value(args.value)
    _write_config_value(args.config, args.key, parsed)
    payload = sanitize_config(load_config(args.config))
    print(json.dumps({"key": args.key, "value": get_config_value(payload, args.key)}, ensure_ascii=False, indent=2))
    return 0


def _set_role_models_command(args: argparse.Namespace) -> int:
    model_keys = [item.strip() for item in args.models.split(",") if item.strip()]
    _write_config_value(args.config, f"models.{args.role}", model_keys)
    payload = sanitize_config(load_config(args.config))
    print(json.dumps({"role": args.role, "models": get_config_value(payload, f"models.{args.role}")}, ensure_ascii=False, indent=2))
    return 0


def _add_case_command(args: argparse.Namespace) -> int:
    orchestrator = _orchestrator(args.config)
    skills = [item.strip() for item in args.skills.split(",") if item.strip()] if args.skills else []
    result = orchestrator.save_case(
        suite_path=args.suite,
        case_payload={
            "id": args.case_id,
            "test_steps": args.test_steps,
            "task": args.task,
            "skills": skills,
            "expected_success": not args.expected_failure,
            "description": args.description,
        },
        overwrite=args.overwrite,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def _summarize_manual_skill_command(args: argparse.Namespace) -> int:
    orchestrator = _orchestrator(args.config)
    case_ids = [item.strip() for item in args.cases.split(",") if item.strip()] if args.cases else []
    result = orchestrator.summarize_manual_results_to_skill(
        name=args.name,
        case_ids=case_ids,
        description=args.description,
        results_path=args.manual_results,
        overwrite=args.overwrite,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def _run_shell_command_cli(args: argparse.Namespace) -> int:
    orchestrator = _orchestrator(args.config)
    env_payload = parse_config_value(args.env) if args.env else {}
    if env_payload and not isinstance(env_payload, dict):
        raise ValueError("env must be a JSON object")
    result = orchestrator.run_shell_command(
        command=args.command,
        cwd=args.cwd,
        target_profile=args.target_profile,
        timeout=args.timeout,
        env=env_payload,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("success") else 1


def _list_example_teststeps(project_root: Path) -> list[dict]:
    examples_dir = project_root / "examples" / "teststeps"
    items: list[dict] = []
    if not examples_dir.exists():
        return items
    for file_path in sorted(examples_dir.glob("*.json")):
        try:
            plan, score = TestStepLoader.load(str(file_path))
            items.append(
                {
                    "name": plan.name,
                    "path": str(file_path.relative_to(project_root)),
                    "description": plan.description,
                    "target": plan.target,
                    "target_profile": plan.target_profile,
                    "step_count": len(plan.steps),
                    "complexity_score": score,
                }
            )
        except Exception as exc:
            items.append({"name": file_path.stem, "path": str(file_path.relative_to(project_root)), "error": str(exc)})
    return items


def _list_catalogs(project_root: Path) -> list[dict]:
    catalogs_dir = project_root / "catalogs"
    items: list[dict] = []
    if not catalogs_dir.exists():
        return items
    for file_path in sorted(catalogs_dir.glob("*.json")):
        try:
            payload = json.loads(file_path.read_text(encoding="utf-8"))
        except Exception as exc:
            items.append({"name": file_path.stem, "path": str(file_path.relative_to(project_root)), "error": str(exc)})
            continue
        items.append(
            {
                "name": str(payload.get("name", file_path.stem)),
                "path": str(file_path.relative_to(project_root)),
                "case_count": len(payload.get("cases", [])),
            }
        )
    return items


def _recent_runs(orchestrator: EmbeddedAgentOrchestrator) -> list[dict]:
    items: list[dict] = []
    for payload in orchestrator.history.latest_runs():
        items.append(
            {
                "run_id": payload.get("run_id", ""),
                "task": payload.get("task", ""),
                "plan_name": payload.get("plan_name", ""),
                "passed": bool(payload.get("passed", False)),
                "skills": payload.get("skills", []),
                "route_reason": payload.get("route_reason", ""),
                "report_file": payload.get("report_file", ""),
                "generated_skill_file": payload.get("generated_skill_file", ""),
            }
        )
    return items


def _manual_results(orchestrator: EmbeddedAgentOrchestrator) -> dict:
    return orchestrator.manual_results()


def _report_kind(file_path: Path) -> str:
    if file_path.name == "manual-50-case-summary.md":
        return "manual-summary"
    if file_path.name.startswith("suite-"):
        return "suite"
    return "run"


def _report_metadata(file_path: Path) -> dict:
    metadata_file = file_path.with_suffix(".json")
    if not metadata_file.exists():
        return {}
    try:
        payload = json.loads(metadata_file.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return payload if isinstance(payload, dict) else {}


def _list_reports(orchestrator: EmbeddedAgentOrchestrator) -> dict:
    project_root = Path(orchestrator.project_root).resolve()
    items: list[dict] = []
    for file_path in sorted(orchestrator.reports_dir.glob("*.md"), key=lambda item: item.stat().st_mtime, reverse=True):
        stats = file_path.stat()
        metadata = _report_metadata(file_path)
        items.append(
            {
                "name": file_path.name,
                "path": str(file_path.relative_to(project_root)),
                "kind": _report_kind(file_path),
                "updated_at": datetime.fromtimestamp(stats.st_mtime, tz=timezone.utc).astimezone().isoformat(timespec="seconds"),
                "size": stats.st_size,
                "task": str(metadata.get("task", "")),
                "plan_name": str(metadata.get("plan_name", "")),
                "passed": metadata.get("passed"),
                "skills": metadata.get("skills", []),
                "route_reason": str(metadata.get("route_reason", "")),
            }
        )
    return {"reports": items, "manual_results": _manual_results(orchestrator)}


def _resolve_report_path(orchestrator: EmbeddedAgentOrchestrator, report_path: str) -> Path:
    if not report_path:
        raise ValueError("path is required")
    project_root = Path(orchestrator.project_root).resolve()
    candidate = Path(report_path)
    if candidate.is_absolute():
        candidate = candidate.resolve()
    else:
        candidate = (project_root / report_path).resolve()
    reports_root = orchestrator.reports_dir.resolve()
    if candidate != reports_root and reports_root not in candidate.parents:
        raise ValueError("report path must stay inside reports directory")
    if not candidate.exists() or not candidate.is_file():
        raise ValueError("report not found")
    return candidate


def _build_overview(config_path: str, orchestrator: EmbeddedAgentOrchestrator) -> dict:
    project_root = Path(orchestrator.project_root)
    config = sanitize_config(load_config(config_path))
    default_suite = project_root / "catalogs" / "embedded_regression_suite.json"
    suite_payload: dict[str, Any] = {}
    if default_suite.exists():
        suite_name, cases = orchestrator.list_cases(str(default_suite))
        suite_payload = {"name": suite_name, "path": str(default_suite.relative_to(project_root)), "cases": [case.__dict__ for case in cases]}
    return {
        "config": config,
        "models": orchestrator.list_models(),
        "skills": orchestrator.list_skills(detailed=True),
        "targets": orchestrator.list_targets(),
        "plugins": orchestrator.list_plugins(),
        "examples": _list_example_teststeps(project_root),
        "catalogs": _list_catalogs(project_root),
        "default_suite": suite_payload,
        "recent_runs": _recent_runs(orchestrator),
        "manual_results": _manual_results(orchestrator),
    }


def _web_command(args: argparse.Namespace) -> int:
    def callback(payload: dict) -> dict:
        orchestrator = _orchestrator(args.config)
        action = str(payload.get("action", "run")).strip() or "run"
        if action == "overview":
            return _build_overview(args.config, orchestrator)
        if action == "manual-results":
            return _manual_results(orchestrator)
        if action == "list-reports":
            return _list_reports(orchestrator)
        if action == "read-report":
            report_path = str(payload.get("path", "")).strip()
            report_file = _resolve_report_path(orchestrator, report_path)
            return {
                "name": report_file.name,
                "path": str(report_file.relative_to(Path(orchestrator.project_root).resolve())),
                "kind": _report_kind(report_file),
                "content": report_file.read_text(encoding="utf-8"),
                "metadata": _report_metadata(report_file),
            }
        if action == "validate-steps":
            test_steps = str(payload.get("test_steps", "")).strip()
            if not test_steps:
                raise ValueError("test_steps is required")
            plan, complexity_score = TestStepLoader.load(test_steps)
            return {
                "name": plan.name,
                "target": plan.target,
                "target_profile": plan.target_profile,
                "difficulty": plan.difficulty,
                "step_count": len(plan.steps),
                "complexity_score": complexity_score,
            }
        if action == "config-show":
            return sanitize_config(load_config(args.config))
        if action == "config-batch-set":
            updates = payload.get("updates", {})
            if not isinstance(updates, dict) or not updates:
                raise ValueError("updates is required")
            raw = load_raw_config(args.config)
            for key, value in updates.items():
                set_config_value(raw, str(key), value)
            save_raw_config(args.config, raw)
            return {"updated": sorted(updates), "config": sanitize_config(load_config(args.config))}
        if action == "config-get":
            key = str(payload.get("key", "")).strip()
            if not key:
                raise ValueError("key is required")
            return {"key": key, "value": get_config_value(sanitize_config(load_config(args.config)), key)}
        if action == "config-set":
            key = str(payload.get("key", "")).strip()
            if not key:
                raise ValueError("key is required")
            _write_config_value(args.config, key, payload.get("value"))
            return {"key": key, "value": get_config_value(sanitize_config(load_config(args.config)), key)}
        if action == "probe-models":
            return {"models": orchestrator.probe_models()}
        if action == "list-models":
            return {"models": orchestrator.list_models()}
        if action == "list-plugins":
            return {"plugins": orchestrator.list_plugins()}
        if action == "list-targets":
            return {"targets": orchestrator.list_targets()}
        if action == "list-skills":
            return {"skills": orchestrator.list_skills(detailed=True)}
        if action == "generate-test-steps":
            skills = payload.get("skills", [])
            if isinstance(skills, str):
                skills = [item.strip() for item in skills.split(",") if item.strip()]
            if not skills:
                raise ValueError("skills is required")
            return orchestrator.generate_test_steps(
                task=str(payload.get("task", "")).strip(),
                skills=list(skills),
                output_path=str(payload.get("output", "")).strip(),
                target=str(payload.get("target", "embedded-linux")).strip() or "embedded-linux",
                target_profile=str(payload.get("target_profile", "local")).strip() or "local",
            )
        if action == "add-case":
            suite = str(payload.get("suite", "")).strip()
            if not suite:
                raise ValueError("suite is required")
            case_payload = {
                "id": str(payload.get("id", "")).strip(),
                "test_steps": str(payload.get("test_steps", "")).strip(),
                "task": str(payload.get("task", "")).strip(),
                "skills": payload.get("skills", []),
                "expected_success": bool(payload.get("expected_success", True)),
                "description": str(payload.get("description", "")).strip(),
            }
            return orchestrator.save_case(suite_path=suite, case_payload=case_payload, overwrite=bool(payload.get("overwrite", False)))
        if action == "summarize-manual-skill":
            name = str(payload.get("name", "")).strip()
            if not name:
                raise ValueError("name is required")
            case_ids = payload.get("case_ids", payload.get("cases", []))
            if isinstance(case_ids, str):
                case_ids = [item.strip() for item in case_ids.split(",") if item.strip()]
            if case_ids and not isinstance(case_ids, list):
                raise ValueError("case_ids must be a list")
            return orchestrator.summarize_manual_results_to_skill(
                name=name,
                case_ids=list(case_ids) if isinstance(case_ids, list) else [],
                description=str(payload.get("description", "")).strip(),
                results_path=str(payload.get("manual_results", "")).strip(),
                overwrite=bool(payload.get("overwrite", False)),
            )
        if action == "run-shell-command":
            command = str(payload.get("command", "")).strip()
            if not command:
                raise ValueError("command is required")
            env_payload = payload.get("env", {})
            if isinstance(env_payload, str):
                env_payload = parse_config_value(env_payload) if env_payload.strip() else {}
            if env_payload and not isinstance(env_payload, dict):
                raise ValueError("env must be an object")
            return orchestrator.run_shell_command(
                command=command,
                cwd=str(payload.get("cwd", "")).strip(),
                target_profile=str(payload.get("target_profile", "local")).strip() or "local",
                timeout=int(payload.get("timeout", 30) or 30),
                env=env_payload,
            )
        if action == "agent-chat":
            message = str(payload.get("message", "")).strip()
            if not message:
                raise ValueError("message is required")
            history = payload.get("history", [])
            if not isinstance(history, list):
                raise ValueError("history must be a list")
            return orchestrator.chat(message=message, history=history)
        if action == "set-skill":
            name = str(payload.get("name", "")).strip()
            if not name:
                raise ValueError("name is required")
            _write_config_value(args.config, f"skills.entries.{name}.enabled", bool(payload.get("enabled", True)))
            return {"skill": _orchestrator(args.config).skills.describe_skill(name)}
        if action == "set-role-models":
            role = str(payload.get("role", "")).strip()
            if not role:
                raise ValueError("role is required")
            models = payload.get("models", [])
            if isinstance(models, str):
                models = [item.strip() for item in models.split(",") if item.strip()]
            _write_config_value(args.config, f"models.{role}", list(models))
            return {"role": role, "models": get_config_value(sanitize_config(load_config(args.config)), f"models.{role}")}
        if action == "run-suite":
            suite = str(payload.get("suite", "")).strip()
            if not suite:
                raise ValueError("suite is required")
            return orchestrator.run_suite(suite).__dict__
        if action == "list-cases":
            suite = str(payload.get("suite", "")).strip()
            if not suite:
                raise ValueError("suite is required")
            suite_name, cases = orchestrator.list_cases(suite)
            return {"suite": suite_name, "cases": [case.__dict__ for case in cases]}
        if action == "run-case":
            suite = str(payload.get("suite", "")).strip()
            case_id = str(payload.get("case", "")).strip()
            if not suite or not case_id:
                raise ValueError("suite and case are required")
            return orchestrator.run_case(suite, case_id)

        test_steps = str(payload.get("test_steps", "")).strip()
        if not test_steps:
            raise ValueError("test_steps is required")
        task = str(payload.get("task", "")).strip()
        skills = payload.get("skills", [])
        if isinstance(skills, str):
            skills = [item.strip() for item in skills.split(",") if item.strip()]
        result = orchestrator.run(test_steps_path=test_steps, task=task, use_skills=list(skills))
        return result.__dict__

    run_web_server(args.host, args.port, callback)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "run":
        return _run_command(args)
    if args.command == "validate-steps":
        return _validate_command(args)
    if args.command == "run-suite":
        return _run_suite_command(args)
    if args.command == "generate-test-steps":
        return _generate_test_steps_command(args)
    if args.command == "list-cases":
        return _list_cases_command(args)
    if args.command == "run-case":
        return _run_case_command(args)
    if args.command == "probe-models":
        return _probe_models_command(args)
    if args.command == "list-models":
        return _list_models_command(args)
    if args.command == "list-plugins":
        return _list_plugins_command(args)
    if args.command == "list-targets":
        return _list_targets_command(args)
    if args.command == "list-skills":
        return _list_skills_command(args)
    if args.command == "enable-skill":
        return _enable_skill_command(args)
    if args.command == "disable-skill":
        return _disable_skill_command(args)
    if args.command == "config-show":
        return _config_show_command(args)
    if args.command == "config-get":
        return _config_get_command(args)
    if args.command == "config-set":
        return _config_set_command(args)
    if args.command == "set-role-models":
        return _set_role_models_command(args)
    if args.command == "add-case":
        return _add_case_command(args)
    if args.command == "summarize-manual-skill":
        return _summarize_manual_skill_command(args)
    if args.command == "run-shell-command":
        return _run_shell_command_cli(args)
    if args.command == "web":
        return _web_command(args)

    parser.print_help()
    return 0
