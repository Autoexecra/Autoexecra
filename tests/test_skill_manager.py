import json
from pathlib import Path

from src.skills import SkillManager


def test_skill_manager_respects_enabled_flag(tmp_path: Path) -> None:
    skills_dir = tmp_path / "skills"
    skills_dir.mkdir()
    (skills_dir / "demo.skill.json").write_text(
        json.dumps(
            {
                "name": "demo",
                "description": "demo skill",
                "pre_steps": [
                    {
                        "id": "demo_01",
                        "name": "echo",
                        "command": "echo demo",
                        "timeout": 5,
                        "expect": {"contains": "demo", "exit_code": 0},
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    config = {"skills": {"entries": {"demo": {"enabled": False}}}}
    manager = SkillManager(str(skills_dir), config=config)

    listed = manager.list_skills(detailed=True)
    assert listed[0]["enabled"] is False
    assert manager.build_pre_steps(["demo"]) == []


def test_skill_manager_loads_markdown_and_cowagent_skills(tmp_path: Path) -> None:
    skills_dir = tmp_path / "skills"
    skills_dir.mkdir()

    markdown_skill = skills_dir / "ssh-helper.skill.md"
    markdown_skill.write_text(
        """---
name: ssh-helper
description: Helper skill for SSH smoke checks
---

# SSH Helper

Use this skill when a helper server must run simple verification commands.
""",
        encoding="utf-8",
    )
    (skills_dir / "ssh-helper.pre_steps.json").write_text(
        json.dumps(
            [
                {
                    "id": "ssh_pre",
                    "name": "ssh helper",
                    "command": "echo helper",
                    "timeout": 5,
                    "expect": {"contains": "helper", "exit_code": 0},
                }
            ]
        ),
        encoding="utf-8",
    )

    cow_skill = skills_dir / "remote-iperf"
    cow_skill.mkdir()
    (cow_skill / "SKILL.md").write_text(
        """---
name: remote-iperf
description: Generate iperf helper-server test steps
---

# Remote Iperf

Use this skill when a helper server should participate in bandwidth validation.
""",
        encoding="utf-8",
    )
    (cow_skill / "test_steps.template.json").write_text(
        json.dumps(
            {
                "name": "iperf-template",
                "steps": [
                    {
                        "id": "helper_01",
                        "name": "check helper iperf",
                        "executor": "ssh",
                        "target_profile": "helper_ssh",
                        "command": "command -v iperf3 || command -v iperf",
                        "timeout": 15,
                        "expect": {"exit_code": 0},
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    manager = SkillManager(str(skills_dir), config={})

    skill_names = manager.list_skills()
    assert "ssh-helper" in skill_names
    assert "remote-iperf" in skill_names
    assert manager.load_skill("ssh-helper", include_disabled=True)["format"] == "markdown"
    assert manager.load_skill("remote-iperf", include_disabled=True)["format"] == "cowagent"
    assert manager.load_skill("remote-iperf", include_disabled=True)["test_steps_template"]["steps"][0]["executor"] == "ssh"
