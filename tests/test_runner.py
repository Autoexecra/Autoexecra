import json
import os
from pathlib import Path

from src.test_runner import EmbeddedTestRunner, TestStepLoader


def test_load_and_run_steps(tmp_path: Path) -> None:
    step_file = tmp_path / "steps.json"
    payload = {
        "name": "unit_smoke",
        "target": "local",
        "steps": [
            {
                "id": "s1",
                "name": "echo",
                "command": "echo hello",
                "timeout": 5,
                "expect": {"contains": "hello", "exit_code": 0},
            },
            {
                "id": "s2",
                "name": "regex-and-file",
                "command": "mkdir -p tmp && echo ready > tmp/status.txt && echo VALUE=42",
                "timeout": 5,
                "expect": {"regex": "VALUE=\\d+", "file_exists": "tmp/status.txt", "exit_code": 0},
            }
        ],
    }
    step_file.write_text(json.dumps(payload), encoding="utf-8")

    plan, score = TestStepLoader.load(str(step_file))
    assert plan.name == "unit_smoke"
    assert score >= 1

    runner = EmbeddedTestRunner(str(tmp_path))
    result = runner.run(plan)
    assert result.passed is True
    assert len(result.step_results) == 2
    assert result.step_results[0].passed is True
    assert result.step_results[1].passed is True


def test_retry_and_cwd_support(tmp_path: Path) -> None:
    work_dir = tmp_path / "work"
    work_dir.mkdir()
    state_file = work_dir / "state.txt"
    step_file = tmp_path / "retry.json"
    payload = {
        "name": "retry_case",
        "steps": [
            {
                "id": "s1",
                "name": "retry-once",
                "command": "if [ -f state.txt ]; then echo ok; else touch state.txt; echo first; exit 1; fi",
                "cwd": "work",
                "retry": 1,
                "timeout": 5,
                "expect": {"contains": "ok", "exit_code": 0, "file_exists": "state.txt"},
            }
        ],
    }
    step_file.write_text(json.dumps(payload), encoding="utf-8")

    plan, _ = TestStepLoader.load(str(step_file))
    runner = EmbeddedTestRunner(str(tmp_path))
    result = runner.run(plan)

    assert result.passed is True
    assert result.step_results[0].attempt == 2
    assert state_file.exists()


def test_ssh_executor_uses_target_profile_and_remote_file_check(tmp_path: Path) -> None:
        fake_ssh = tmp_path / "fake_ssh.sh"
        fake_ssh.write_text(
                """#!/usr/bin/env bash
set -u
while [ $# -gt 0 ]; do
    case "$1" in
        -p|-i)
            shift 2
            ;;
        -o)
            shift 2
            ;;
        -* )
            shift
            ;;
        * )
            break
            ;;
    esac
done
if [ $# -lt 2 ]; then
    exit 97
fi
dest="$1"
shift
remote_command="$1"
eval "$remote_command"
""",
                encoding="utf-8",
        )
        fake_ssh.chmod(0o755)

        remote_root = tmp_path / "remote-work"
        config = {
                "targets": {
                        "entries": {
                                "helper_ssh": {
                                        "type": "ssh",
                                        "enabled": True,
                                        "host": "helper.example",
                                        "username": "tester",
                                        "port": 2222,
                                        "workspace": str(remote_root),
                                        "ssh_command": str(fake_ssh),
                                        "options": ["-o", "BatchMode=yes"],
                                }
                        }
                }
        }
        step_file = tmp_path / "ssh.json"
        payload = {
                "name": "ssh_case",
                "target_profile": "helper_ssh",
                "steps": [
                        {
                                "id": "ssh_01",
                                "name": "remote echo",
                                "executor": "ssh",
                                "cwd": "iperf-session",
                                "command": "echo REMOTE_OK > status.txt && echo helper:$PWD",
                                "timeout": 5,
                                "expect": {"contains": "iperf-session", "file_exists": "status.txt", "exit_code": 0},
                        }
                ],
        }
        step_file.write_text(json.dumps(payload), encoding="utf-8")

        plan, _ = TestStepLoader.load(str(step_file))
        runner = EmbeddedTestRunner(str(tmp_path), config=config)
        result = runner.run(plan)

        assert result.passed is True
        assert result.step_results[0].executor == "ssh"
        assert result.step_results[0].target_profile == "helper_ssh"
        assert (remote_root / "iperf-session" / "status.txt").exists()
