from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .base import AgentState, make_schedule


@dataclass
class NpcAgent:
    profile: dict[str, Any]
    state: AgentState

    @classmethod
    def from_profile(cls, profile: dict[str, Any]) -> "NpcAgent":
        schedule = profile.get("default_schedule", {}).get("weekday", [])
        state = AgentState(
            agent_id=profile["id"],
            agent_type="npc",
            sim_tier=profile["sim_tier"],
            current_place_id=profile["home_place_id"],
            mood="Neutral",
            mood_text=f"{profile['display_name']} is following today's routine.",
            today_schedule=make_schedule(schedule),
        )
        return cls(profile=profile, state=state)

    @property
    def symbol(self) -> str:
        if self.state.sim_tier == "full_persona":
            return "N"
        if self.state.sim_tier == "routine":
            return "n"
        return "c"
