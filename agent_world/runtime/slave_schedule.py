from __future__ import annotations

import hashlib

# Deterministic autonomous schedule for the slave during run-days.
#
# Every decision here is a pure function of (seed, day_key, hour[, npc_id])
# hashed through sha256 -- the same idiom as runtime/scheduler.py -- so a
# clean-slate rerun with the same seed is byte-identical and a save/load
# cycle never depends on mutable RNG state.

SLAVE_HOME_PLACE_ID = "place.player_home.room"

# Run-day social budgets. Ambient NPC-NPC interactions used to be capped at
# 12 LIFETIME (the town's social life froze 30 minutes into day 1); they are
# now capped at 12 per simulated day.
AMBIENT_INTERACTIONS_PER_DAY = 12
SLAVE_TALKS_PER_DAY = 2
SLAVE_TALK_PROBABILITY = 0.45
# Familiarity bump from sharing a place with the slave: once per day per edge.
SLAVE_COLOCATION_BUMPS_PER_DAY = 1

# Outing slots: (name, start_hour inclusive, end_hour exclusive, candidates).
# Candidates are places that are always visible_to_slave and plausibly busy,
# chosen so the route crosses NPC schedules (cafe/station mornings, school
# courtyard lunch, library/arcade/makerspace afternoons, seawall evenings).
OUTING_SLOTS: tuple[tuple[str, int, int, tuple[str, ...]], ...] = (
    ("morning", 9, 12, ("place.station", "place.shopping_street", "place.cafe", "place.school.courtyard")),
    ("lunch", 12, 14, ("place.cafe", "place.school.courtyard", "place.shopping_street")),
    (
        "afternoon",
        14,
        17,
        (
            "place.library",
            "place.arcade",
            "place.makerspace",
            "place.seawall",
            "place.shopping_street",
            "place.flower_farm",
            "place.observatory",
            "place.wetland",
        ),
    ),
    ("evening", 17, 19, ("place.cafe", "place.seawall", "place.library", "place.shopping_street")),
)

TALK_MESSAGE = "今天在镇上过得怎么样？"


def slot_for_hour(hour: int) -> str | None:
    for name, start, end, _candidates in OUTING_SLOTS:
        if start <= hour < end:
            return name
    return None


def scheduled_place(seed: int, day_key: str, hour: int) -> str:
    """Where the slave stands this hour: home at night, one slot-picked town place per outing block."""
    slot = slot_for_hour(hour)
    if slot is None:
        return SLAVE_HOME_PLACE_ID
    candidates = next(candidates for name, _start, _end, candidates in OUTING_SLOTS if name == slot)
    digest = hashlib.sha256(f"{seed}|{day_key}|{slot}".encode("utf-8")).hexdigest()
    return candidates[int(digest[:8], 16) % len(candidates)]


def is_social_hour(hour: int) -> bool:
    return slot_for_hour(hour) is not None


def talk_roll(seed: int, day_key: str, hour: int, npc_id: str) -> bool:
    """Deterministic per-hour per-NPC draw for slave-initiated small talk."""
    digest = hashlib.sha256(f"{seed}|{day_key}|slave_talk|{hour}|{npc_id}".encode("utf-8")).hexdigest()
    return (int(digest[:8], 16) / 0xFFFFFFFF) < SLAVE_TALK_PROBABILITY
