import json
from pathlib import Path

from src.config import load_config
from src.orchestrator import EmbeddedAgentOrchestrator


def test_orchestrator_generates_report_and_skill(tmp_path: Path) -> None:
    config_file = tmp_path / "config.json"
    config_file.write_text("{}", encoding="utf-8")

    skills_dir = tmp_path / "skills"
    skills_dir.mkdir()
    (skills_dir / "basic_env.skill.json").write_text(
        json.dumps(
            {
                "name": "basic_env",
                "pre_steps": [
                    {
                        "id": "pre_01",
                        "name": "echo env",
                        "command": "echo ENV_OK",
                        "timeout": 5,
                        "expect": {"contains": "ENV_OK", "exit_code": 0},
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    steps_file = tmp_path / "steps.json"
    steps_file.write_text(
        json.dumps(
            {
                "name": "orchestrator_test",
                "auto_skills": ["basic_env"],
                "steps": [
                    {
                        "id": "s1",
                        "name": "echo",
                        "command": "echo pass",
                        "timeout": 5,
                        "expect": {"contains": "pass", "exit_code": 0},
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    config = load_config(str(config_file))
    orchestrator = EmbeddedAgentOrchestrator(config=config, project_root=str(tmp_path))
    result = orchestrator.run(str(steps_file), task="unit")

    assert result.success is True
    assert Path(result.report_file).exists()
    assert Path(result.generated_skill_file).exists()
    assert result.validator_model
    assert result.skill_model


def test_run_suite_matches_expected_failure(tmp_path: Path) -> None:
    config_file = tmp_path / "config.json"
    config_file.write_text("{}", encoding="utf-8")

    suite_dir = tmp_path / "catalogs"
    suite_dir.mkdir()

    success_steps = tmp_path / "success.json"
    success_steps.write_text(
        json.dumps(
            {
                "name": "ok_case",
                "steps": [
                    {
                        "id": "ok_01",
                        "name": "ok",
                        "command": "echo ok",
                        "timeout": 5,
                        "expect": {"contains": "ok", "exit_code": 0},
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    failure_steps = tmp_path / "failure.json"
    failure_steps.write_text(
        json.dumps(
            {
                "name": "fail_case",
                "steps": [
                    {
                        "id": "fail_01",
                        "name": "fail",
                        "command": "echo boom >&2; exit 2",
                        "timeout": 5,
                        "expect": {"exit_code": 0},
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    suite_file = suite_dir / "suite.json"
    suite_file.write_text(
        json.dumps(
            {
                "name": "suite",
                "cases": [
                    {"id": "ok", "test_steps": str(success_steps), "expected_success": True},
                    {"id": "fail", "test_steps": str(failure_steps), "expected_success": False},
                ],
            }
        ),
        encoding="utf-8",
    )

    config = load_config(str(config_file))
    orchestrator = EmbeddedAgentOrchestrator(config=config, project_root=str(tmp_path))
    suite_result = orchestrator.run_suite(str(suite_file))

    assert suite_result.passed is True
    assert Path(suite_result.report_file).exists()
    assert len(suite_result.cases) == 2


def test_run_case_returns_matched_expectation(tmp_path: Path) -> None:
    config_file = tmp_path / "config.json"
    config_file.write_text("{}", encoding="utf-8")

    steps_file = tmp_path / "steps.json"
    steps_file.write_text(
        json.dumps(
            {
                "name": "case_ok",
                "steps": [
                    {
                        "id": "s1",
                        "name": "echo",
                        "command": "echo ok",
                        "timeout": 5,
                        "expect": {"contains": "ok", "exit_code": 0},
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    suite_file = tmp_path / "suite.json"
    suite_file.write_text(
        json.dumps(
            {
                "name": "single_suite",
                "cases": [
                    {"id": "one", "test_steps": str(steps_file), "expected_success": True},
                ],
            }
        ),
        encoding="utf-8",
    )

    config = load_config(str(config_file))
    orchestrator = EmbeddedAgentOrchestrator(config=config, project_root=str(tmp_path))
    result = orchestrator.run_case(str(suite_file), "one")

    assert result["matched_expectation"] is True
    assert result["result"]["success"] is True


def test_generate_test_steps_uses_skill_template_fallback(tmp_path: Path) -> None:
    config_file = tmp_path / "config.json"
    config_file.write_text("{}", encoding="utf-8")

    skills_dir = tmp_path / "skills"
    skills_dir.mkdir()
    skill_dir = skills_dir / "remote-iperf"
    skill_dir.mkdir()
    (skill_dir / "SKILL.md").write_text(
        """---
name: remote-iperf
description: Remote iperf helper workflow
---

# Remote Iperf

Generate test steps that coordinate a helper server over SSH.
""",
        encoding="utf-8",
    )
    (skill_dir / "test_steps.template.json").write_text(
        json.dumps(
            {
                "name": "remote-iperf-generated",
                "steps": [
                    {
                        "id": "helper_01",
                        "name": "helper uname",
                        "executor": "ssh",
                        "target_profile": "helper_ssh",
                        "command": "uname -a",
                        "timeout": 10,
                        "expect": {"exit_code": 0},
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    config = load_config(str(config_file))
    orchestrator = EmbeddedAgentOrchestrator(config=config, project_root=str(tmp_path))
    output_file = tmp_path / "generated.json"
    result = orchestrator.generate_test_steps(
        task="通过 helper server 生成 iperf 预检查步骤",
        skills=["remote-iperf"],
        output_path=str(output_file),
        target="embedded-linux-with-helper",
        target_profile="helper_ssh",
    )

    assert output_file.exists()
    assert result["plan"]["target_profile"] == "helper_ssh"
    assert result["plan"]["steps"][0]["executor"] == "ssh"
    assert result["fallback"] is True
