from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class MasterAgent:
    """Ring0 world manager facade; all privileged changes are audited."""

    agent_id: str = "master.world"
    hidden_lore: dict[str, Any] = field(default_factory=dict)

    def audit(self, action: str, sim_time: str, payload: dict[str, Any]) -> dict[str, Any]:
        return {
            "event_id": f"audit.{sim_time}.{action}".replace(":", "").replace("+", ""),
            "actor_id": self.agent_id,
            "action": action,
            "sim_time": sim_time,
            "payload": payload,
        }

    def can_read_hidden(self, actor_id: str) -> bool:
        return actor_id == self.agent_id
