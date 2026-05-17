from __future__ import annotations

from typing import Any

from .npc import NpcAgent


class NpcTierPolicy:
    def should_tick(self, npc: NpcAgent, tick_index: int) -> bool:
        if npc.state.sim_tier == "full_persona":
            return True
        if npc.state.sim_tier == "routine":
            return tick_index % 2 == 0
        return False

    def choose_place(self, npc: NpcAgent, hour: int, fallback_places: list[str]) -> str:
        if npc.state.sim_tier == "static_chatbot":
            return npc.profile["work_place_id"]
        schedule = npc.profile.get("default_schedule", {}).get("weekday", [])
        active_name = None
        for raw_hour, name in schedule:
            if int(raw_hour) % 24 <= hour:
                active_name = name
        if not active_name:
            return npc.profile["home_place_id"]
        return _place_for_task(str(active_name), npc.profile, fallback_places)


def _place_for_task(task_name: str, profile: dict[str, Any], fallback_places: list[str]) -> str:
    task = task_name.lower()
    mapping = {
        "commute": "place.station",
        "class": "place.school.classroom_2b",
        "courtyard_lunch": "place.school.courtyard",
        "student_council": "place.school.club_building",
        "cafe_or_home": "place.cafe",
        "photo_walk": "place.seawall",
        "seawall": "place.seawall",
        "arcade_or_stream": "place.arcade",
        "makerspace": "place.makerspace",
        "microgrid_check": "place.microgrid",
        "library_shift": "place.library",
        "reading": "place.library",
        "festival": "place.shopping_street",
        "station": "place.station",
        "platform": "place.station",
        "observatory": "place.observatory",
        "farm": "place.flower_farm",
    }
    for key, place_id in mapping.items():
        if key in task:
            return place_id
    if "sleep" in task or "home" in task:
        return profile["home_place_id"]
    return profile.get("work_place_id") or fallback_places[0]
