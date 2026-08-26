from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class TaskSpec:
    name: str
    interruptibility: str
    default_duration_minutes: int
    energy_cost: int


class TaskRegistry:
    def __init__(self) -> None:
        self.tasks: dict[str, TaskSpec] = {}
        for name in [
            "sleep",
            "eat",
            "drink",
            "move",
            "observe",
            "talk",
            "wait",
            "study",
            "work",
            "play",
            "reflect",
            "web_research",
            "read_notice_board",
            "prepare_festival_booth",
            "library_archive_rescue",
            "seawall_lost_item_search",
            "play_arcade_challenge",
            "find_lost_item",
            "repair_object",
            "attend_class",
            "shop_item",
        ]:
            self.register(TaskSpec(name=name, interruptibility="interruptible", default_duration_minutes=30, energy_cost=2))

    def register(self, spec: TaskSpec) -> None:
        self.tasks[spec.name] = spec

    def get(self, name: str) -> TaskSpec:
        return self.tasks[name]
