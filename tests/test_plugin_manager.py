from pathlib import Path

from src.events import EventContext, HookEvent
from src.models import StepExpect as EmbeddedStepExpect
from src.models import StepResult as EmbeddedStepResult
from src.models import TestStep as EmbeddedTestStep
from src.plugin_manager import PluginManager


def test_failure_plugin_injects_diagnostic_skills() -> None:
    plugins_dir = Path(__file__).resolve().parent.parent / "plugins"
    manager = PluginManager(str(plugins_dir))
    loaded = manager.load_plugins()

    step = EmbeddedTestStep(id="s1", name="net", command="false", tags=["network"], expect=EmbeddedStepExpect(exit_code=0))
    result = EmbeddedStepResult(
        id="s1",
        name="net",
        command="false",
        passed=False,
        exit_code=1,
        stdout="",
        stderr="",
        duration_seconds=0.1,
        reason="failed",
    )
    ctx = EventContext(HookEvent.STEP_FAILED, {"step": step, "result": result, "inject_failure_skills": []})
    manager.emit_event(ctx)

    assert loaded
    assert "failure_diagnostics" in ctx["inject_failure_skills"]
    assert "network_snapshot" in ctx["inject_failure_skills"]