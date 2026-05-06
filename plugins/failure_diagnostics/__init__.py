from __future__ import annotations

from src.events import EventContext, HookEvent


def register(manager) -> None:
    def on_step_failed(e_context: EventContext, *args, **kwargs) -> None:
        step = e_context.get("step")
        inject_failure_skills = e_context.econtext.setdefault("inject_failure_skills", [])
        if "failure_diagnostics" not in inject_failure_skills:
            inject_failure_skills.append("failure_diagnostics")
        if step and "network" in getattr(step, "tags", []) and "network_snapshot" not in inject_failure_skills:
            inject_failure_skills.append("network_snapshot")

    manager.register_handler(HookEvent.STEP_FAILED, "failure_diagnostics", on_step_failed, priority=100)