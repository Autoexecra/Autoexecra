from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List


class HistoryStore:
    def __init__(self, reports_dir: str, history_limit: int = 20):
        self.reports_dir = Path(reports_dir)
        self.history_limit = max(1, history_limit)
        self.reports_dir.mkdir(parents=True, exist_ok=True)

    def save_run_metadata(self, payload: Dict) -> str:
        run_id = payload.get("run_id")
        file_path = self.reports_dir / f"{run_id}.json"
        file_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return str(file_path)

    def latest_runs(self) -> List[Dict]:
        files = sorted(self.reports_dir.glob("*.json"), reverse=True)
        runs: List[Dict] = []
        for file_path in files[: self.history_limit]:
            try:
                payload = json.loads(file_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                continue
            if isinstance(payload, dict):
                runs.append(payload)
        return runs

    def summarize_failures(self) -> Dict[str, int]:
        summary: Dict[str, int] = {}
        for item in self.latest_runs():
            if not isinstance(item, dict):
                continue
            for step in item.get("failed_steps", []):
                summary[step] = summary.get(step, 0) + 1
        return summary

    def latest_failure_context(self, limit: int = 3) -> List[Dict]:
        failures: List[Dict] = []
        for item in self.latest_runs():
            if not isinstance(item, dict):
                continue
            if not item.get("passed", False):
                failures.append(item)
            if len(failures) >= limit:
                break
        return failures
