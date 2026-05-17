from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class Action:
    action_id: str
    actor_id: str
    type: str
    description: str
    target_place_id: str | None = None
    interruptibility: str = "interruptible"
    energy_cost: int = 0
    status: str = "running"
    payload: dict[str, Any] = field(default_factory=dict)


@dataclass
class ScheduleBlock:
    time: int
    task_name: str
    task_description: str = ""
    payload: dict[str, Any] = field(default_factory=dict)
    sub_task: list[dict[str, Any]] = field(default_factory=list)
    is_empty: bool = False
    is_finish: bool = False


@dataclass
class AgentState:
    agent_id: str
    agent_type: str
    sim_tier: str
    current_place_id: str
    current_action: Action | None = None
    energy_score: int = 80
    hunger_score: int = 80
    hydration_score: int = 80
    mood: str = "Neutral"
    mood_text: str = "刚醒来，有点迷糊。"
    fatigue_tags: list[str] = field(default_factory=list)
    inventory: list[dict[str, Any]] = field(default_factory=list)
    todo_list: list[dict[str, Any]] = field(default_factory=list)
    today_schedule: list[ScheduleBlock] = field(default_factory=list)
    relationship_refs: list[str] = field(default_factory=list)
    flags: dict[str, Any] = field(default_factory=dict)
    pending_messages: list[dict[str, str]] = field(default_factory=list)
    interrupted_action: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        return data

    def tick_needs(self, minutes: int, sleeping: bool = False) -> None:
        hours = minutes / 60
        if sleeping:
            self.energy_score = min(100, int(self.energy_score + 15 * hours))
        else:
            self.energy_score = max(0, int(self.energy_score - 3 * hours))
        self.hunger_score = max(0, int(self.hunger_score - 2 * hours))
        self.hydration_score = max(0, int(self.hydration_score - 3 * hours))
        if self.energy_score < 30 and not any(item.get("task_name") == "rest" for item in self.todo_list):
            self.todo_list.insert(
                0,
                {
                    "task_name": "rest",
                    "task_description": "Energy is low; insert a rest block before non-urgent work.",
                    "priority": "basic_need",
                },
            )
            self.fatigue_tags.append("needs_rest")


def make_schedule(raw_blocks: list[list[Any]] | None) -> list[ScheduleBlock]:
    blocks: list[ScheduleBlock] = []
    for raw in raw_blocks or []:
        if len(raw) < 2:
            continue
        hour = int(raw[0]) % 24
        name = str(raw[1])
        blocks.append(ScheduleBlock(time=hour, task_name=name, task_description=name.replace("_", " ")))
    return blocks


def make_tool_result(
    ok: bool,
    tool_name: str,
    actor_id: str,
    sim_time: str,
    result: dict[str, Any] | None = None,
    state_patch: dict[str, Any] | None = None,
    events: list[dict[str, Any]] | None = None,
    audit: list[dict[str, Any]] | None = None,
    error: dict[str, Any] | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "ok": ok,
        "tool_name": tool_name,
        "actor_id": actor_id,
        "sim_time": sim_time,
        "audit": audit or [],
    }
    if ok:
        payload["result"] = result or {}
        payload["state_patch"] = state_patch or {}
        payload["events"] = events or []
    else:
        payload["error"] = error or {
            "code": "TOOL_FAILED",
            "message": "Tool failed.",
            "retryable": False,
        }
    return payload
