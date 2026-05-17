from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class EventBus:
    events: list[dict[str, Any]] = field(default_factory=list)

    def emit(self, event: dict[str, Any]) -> None:
        self.events.append(event)

    def extend(self, events: list[dict[str, Any]]) -> None:
        self.events.extend(events)

    def by_type(self, event_type: str) -> list[dict[str, Any]]:
        return [event for event in self.events if event.get("type") == event_type]
