from __future__ import annotations

from enum import Enum


class HookEvent(Enum):
    BEFORE_ROUTE = 1
    AFTER_ROUTE = 2
    BEFORE_PLAN = 3
    AFTER_PLAN = 4
    BEFORE_STEP = 5
    AFTER_STEP = 6
    STEP_FAILED = 7
    BEFORE_REPORT = 8
    AFTER_REPORT = 9
    BEFORE_SKILL_GENERATION = 10
    AFTER_SKILL_GENERATION = 11
    BEFORE_SUITE = 12
    AFTER_SUITE = 13


class EventAction(Enum):
    CONTINUE = 1
    BREAK = 2
    BREAK_PASS = 3


class EventContext:
    def __init__(self, event: HookEvent, econtext: dict | None = None):
        self.event = event
        self.econtext = econtext or {}
        self.action = EventAction.CONTINUE

    def __getitem__(self, key):
        return self.econtext[key]

    def __setitem__(self, key, value):
        self.econtext[key] = value

    def get(self, key, default=None):
        return self.econtext.get(key, default)

    def is_break(self) -> bool:
        return self.action in (EventAction.BREAK, EventAction.BREAK_PASS)
