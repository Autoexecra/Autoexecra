from __future__ import annotations

import importlib
import sys
from pathlib import Path
from typing import Callable, Dict, List

from src.events import EventAction, EventContext, HookEvent


class PluginManager:
    def __init__(self, plugins_dir: str, config: Dict | None = None):
        self.plugins_dir = Path(plugins_dir)
        self.handlers: Dict[HookEvent, List[Dict]] = {}
        self.loaded_modules: Dict[str, object] = {}
        self.config = config or {}

    def is_plugin_enabled(self, name: str) -> bool:
        return bool(self.config.get("plugins", {}).get("entries", {}).get(name, {}).get("enabled", True))

    def register_handler(self, event: HookEvent, name: str, handler: Callable, priority: int = 0) -> None:
        self.handlers.setdefault(event, []).append(
            {
                "name": name,
                "handler": handler,
                "priority": priority,
            }
        )
        self.handlers[event].sort(key=lambda item: item["priority"], reverse=True)

    def load_plugins(self) -> List[str]:
        loaded: List[str] = []
        if not self.plugins_dir.exists():
            return loaded

        parent = str(self.plugins_dir.parent)
        if parent not in sys.path:
            sys.path.insert(0, parent)

        for child in sorted(self.plugins_dir.iterdir()):
            if child.name.startswith("_"):
                continue
            if not self.is_plugin_enabled(child.stem if child.is_file() else child.name):
                continue
            module_name = ""
            if child.is_dir() and (child / "__init__.py").exists():
                module_name = f"plugins.{child.name}"
            elif child.is_file() and child.suffix == ".py":
                module_name = f"plugins.{child.stem}"
            if not module_name:
                continue

            module = importlib.import_module(module_name)
            self.loaded_modules[module_name] = module
            register = getattr(module, "register", None)
            if callable(register):
                register(self)
                loaded.append(module_name)
        return loaded

    def list_plugins(self) -> List[Dict]:
        discovered: List[Dict] = []
        if not self.plugins_dir.exists():
            return discovered
        for child in sorted(self.plugins_dir.iterdir()):
            if child.name.startswith("_"):
                continue
            name = child.stem if child.is_file() else child.name
            discovered.append(
                {
                    "name": name,
                    "enabled": self.is_plugin_enabled(name),
                }
            )
        return discovered

    def emit_event(self, e_context: EventContext, *args, **kwargs) -> EventContext:
        for item in self.handlers.get(e_context.event, []):
            if e_context.action != EventAction.CONTINUE:
                break
            item["handler"](e_context, *args, **kwargs)
        return e_context