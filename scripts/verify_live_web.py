#!/usr/bin/env python3

import argparse
import json
import re
import sys
from pathlib import Path
from urllib.request import Request, urlopen


PAGE_EXPECTATIONS = {
    "/": {"ids": {"themeSelect", "appTabs", "overviewCards", "workflowGrid", "readinessGrid", "recentRuns", "manualSummary"}},
    "/cases": {"ids": {"themeSelect", "appTabs", "caseStats", "caseSuitePath", "caseSearch", "caseLauncher", "caseActionOutput", "newCaseId", "newCaseTestSteps", "caseTerminalLog"}},
    "/runs": {"ids": {"themeSelect", "appTabs", "runOverviewCards", "testStepsPath", "suitePath", "caseId", "exampleQuickFill", "actionOutput", "terminalCommand", "terminalOutput"}},
    "/reports": {"ids": {"themeSelect", "appTabs", "reportCards", "reportSearch", "reportKindFilter", "reportList", "reportViewer", "reportViewerMeta", "manualSkillName", "manualSkillCases", "manualCasePicker", "manualSkillOutput"}},
    "/chat": {"ids": {"themeSelect", "sessionList", "chatOverviewBox", "chatMessages", "chatInput"}},
    "/models": {"ids": {"themeSelect", "rolePlanner", "roleTester", "roleValidator", "roleReporter", "roleSkill", "providerCards", "probeOutput"}},
    "/settings": {"ids": {"themeSelect", "skillsToggles", "targetToggles", "agentJson", "executionJson", "routingJson", "pluginsJson", "skillsJson", "targetsJson", "rawConfig"}},
}


def fetch_text(base_url: str, path: str) -> str:
    with urlopen(f"{base_url}{path}", timeout=120) as response:
        if response.status != 200:
            raise RuntimeError(f"GET {path} returned {response.status}")
        return response.read().decode("utf-8", errors="ignore")


def fetch_json(base_url: str, path: str) -> dict:
    return json.loads(fetch_text(base_url, path))


def post_json(base_url: str, payload: dict) -> dict:
    request = Request(
        f"{base_url}/api/run",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urlopen(request, timeout=180) as response:
        if response.status != 200:
            raise RuntimeError(f"POST /api/run returned {response.status} for {payload.get('action')}")
        return json.loads(response.read().decode("utf-8"))


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)
    print(f"[ok] {message}")


def page_ids(html: str) -> set[str]:
    return set(re.findall(r'id="([^"]+)"', html))


def count_themes_in_shared_js(shared_js: str) -> list[str]:
    match = re.search(r"const THEMES = \[(.*?)\];", shared_js, flags=re.S)
    if not match:
        return []
    return re.findall(r"\{id: '([^']+)'", match.group(1))


def count_themes_in_autoexecra(theme_file: Path) -> set[str]:
    if not theme_file.exists():
        return set()
    content = theme_file.read_text(encoding="utf-8")
    return set(re.findall(r':root\[data-theme="([^"]+)"\]', content))


def verify_pages(base_url: str) -> None:
    for path, expectation in PAGE_EXPECTATIONS.items():
        html = fetch_text(base_url, path)
        ids = page_ids(html)
        missing = sorted(expectation["ids"] - ids)
        require(not missing, f"{path} includes ids: {', '.join(sorted(expectation['ids']))}")


def verify_static_assets(base_url: str, expected_theme_count: int, autoexecra_theme_file: Path | None) -> None:
    shared_js = fetch_text(base_url, "/shared.js")
    index_js = fetch_text(base_url, "/index.js")
    cases_js = fetch_text(base_url, "/cases.js")
    runs_js = fetch_text(base_url, "/runs.js")
    reports_js = fetch_text(base_url, "/reports.js")
    chat_js = fetch_text(base_url, "/chat.js")
    settings_js = fetch_text(base_url, "/settings.js")

    theme_ids = count_themes_in_shared_js(shared_js)
    require(len(theme_ids) >= expected_theme_count, f"shared.js exposes at least {expected_theme_count} themes")
    require("APP_TABS" in shared_js and "initAppTabs" in shared_js, "shared.js includes split-page app tab navigation")
    require("workflowGrid" in fetch_text(base_url, "/") and "href=\"/cases\"" in fetch_text(base_url, "/"), "dashboard exposes workflow entry cards")
    require("buildMetricCards" in index_js and "renderReadiness" in index_js, "index.js focuses on dashboard overview behavior")
    require("caseLauncher" in cases_js and "runCaseById" in cases_js and "saveCase" in cases_js, "cases.js includes case library, one-click execution, and case authoring")
    require("runSuite" in runs_js and "generatePlan" in runs_js and "run-shell-command" in runs_js, "runs.js includes execution-center behavior and the web terminal")
    require("list-reports" in reports_js and "read-report" in reports_js and "summarize-manual-skill" in reports_js, "reports.js includes report list and manual-to-skill behavior")
    require("agent-chat" in chat_js and "runSuggestedCase" in chat_js, "chat.js includes live chat and suggested-case behavior")
    require("config-batch-set" in settings_js and "rawConfig" in settings_js, "settings.js includes complete config save behavior")

    if autoexecra_theme_file is not None and autoexecra_theme_file.exists():
        autoexecra_themes = count_themes_in_autoexecra(autoexecra_theme_file)
        require(len(theme_ids) >= len(autoexecra_themes), f"theme count {len(theme_ids)} is not lower than Autoexecra {len(autoexecra_themes)}")


def verify_api(base_url: str, expected_case_count: int) -> None:
    health = fetch_json(base_url, "/health")
    require(health.get("ok") is True, "/health returns ok=true")

    overview = fetch_json(base_url, "/api/overview")
    require("config" in overview and "skills" in overview and "targets" in overview, "/api/overview returns config, skills, and targets")

    manual = fetch_json(base_url, "/api/manual-results")
    require(manual.get("exists") is True, "/api/manual-results reports the manual regression artifacts")

    cases = post_json(base_url, {"action": "list-cases", "suite": "catalogs/embedded_regression_suite.json"})
    require(len(cases.get("cases", [])) == expected_case_count, f"list-cases returns {expected_case_count} regression cases")

    skills = post_json(base_url, {"action": "list-skills"})
    require(bool(skills.get("skills")), "list-skills returns at least one skill")

    targets = post_json(base_url, {"action": "list-targets"})
    require(bool(targets.get("targets")), "list-targets returns at least one target")

    models = post_json(base_url, {"action": "list-models"})
    require(bool(models.get("models")), "list-models returns at least one model entry")

    chat = post_json(base_url, {"action": "agent-chat", "message": "Recommend a basic regression case for the current board.", "history": []})
    require(bool(chat.get("message")), "agent-chat returns a message")
    require(bool(chat.get("model")) and bool(chat.get("route_model_key")), "agent-chat returns model routing metadata")
    require(isinstance(chat.get("suggested_cases"), list), "agent-chat returns suggested cases")

    reports = post_json(base_url, {"action": "list-reports"})
    require(bool(reports.get("reports")), "list-reports returns at least one report entry")
    selected_report = reports.get("reports", [])[0]
    report_detail = post_json(base_url, {"action": "read-report", "path": selected_report.get("path")})
    require(bool(report_detail.get("content")), "read-report returns report content")
    require(bool(report_detail.get("path")), "read-report returns the selected report path")

    original_timeout = overview.get("config", {}).get("execution", {}).get("default_timeout")
    updated = post_json(base_url, {"action": "config-batch-set", "updates": {"execution.default_timeout": 41}})
    require(updated.get("config", {}).get("execution", {}).get("default_timeout") == 41, "config-batch-set updates execution.default_timeout")
    refreshed = fetch_json(base_url, "/api/overview")
    require(refreshed.get("config", {}).get("execution", {}).get("default_timeout") == 41, "updated execution.default_timeout is visible via /api/overview")
    restored = post_json(base_url, {"action": "config-batch-set", "updates": {"execution.default_timeout": original_timeout}})
    require(restored.get("config", {}).get("execution", {}).get("default_timeout") == original_timeout, "config-batch-set restores execution.default_timeout")

    run_case = post_json(base_url, {"action": "run-case", "suite": "catalogs/embedded_regression_suite.json", "case": "case_01_smoke_basic"})
    require(run_case.get("matched_expectation") is True, "run-case matches the expected outcome")
    require(run_case.get("result", {}).get("success") is True, "run-case reports success=true for case_01_smoke_basic")
    report_file = run_case.get("result", {}).get("report_file")
    require(bool(report_file) and Path(report_file).exists(), "run-case writes a report file on disk")

    shell_command = post_json(base_url, {"action": "run-shell-command", "command": "printf WEB_TERM_OK", "target_profile": "local", "timeout": 15})
    require(shell_command.get("stdout") == "WEB_TERM_OK", "run-shell-command returns stdout for a local command")
    require(shell_command.get("success") is True, "run-shell-command marks zero-exit commands as success")

    validate = post_json(base_url, {"action": "validate-steps", "test_steps": "examples/teststeps/permissions_sanity.json"})
    require(validate.get("step_count", 0) > 0, "validate-steps returns a positive step count")
    require(bool(validate.get("difficulty")), "validate-steps returns a difficulty classification")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Verify a live Embedded Agent web deployment.")
    parser.add_argument("--base-url", default="http://127.0.0.1:8080", help="Base URL of the deployed web service")
    parser.add_argument("--expected-case-count", type=int, default=50, help="Expected regression case count")
    parser.add_argument("--expected-theme-count", type=int, default=20, help="Minimum expected theme count")
    parser.add_argument(
        "--autoexecra-theme-file",
        default="/home/yanggan/luminChat/Autoexecra/autoexecra/webui_static/base.css",
        help="Optional Autoexecra theme source file used for comparison",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    autoexecra_theme_file = Path(args.autoexecra_theme_file) if args.autoexecra_theme_file else None

    verify_pages(args.base_url)
    verify_static_assets(args.base_url, args.expected_theme_count, autoexecra_theme_file)
    verify_api(args.base_url, args.expected_case_count)

    print("[ok] live web verification completed")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"[fail] {exc}", file=sys.stderr)
        raise SystemExit(1)