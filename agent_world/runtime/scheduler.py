from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any, Callable

# Trigger conditions honored by the daily scheduler. Anything else in a
# template's trigger block is a config error (see config/loader validation).
TRIGGER_KEYS = {
    "date",
    "date_gte",
    "date_lte",
    "weather",
    "place_id",
    "relationship_min",
    "probability_per_day",
    "repeat",
}

WEATHER_VALUES = {"clear", "rain", "storm", "fog"}

REPEAT_VALUES = {"once", "daily"}

DEFAULT_RAIN_PROBABILITY = 0.35


def deterministic_weather(seed: int, day_key: str, rain_probability: float = DEFAULT_RAIN_PROBABILITY) -> str:
    """Deterministic daily weather keyed on the world seed and day.

    The town has no live weather service; weather is a stable pseudo-random
    function of (seed, day) so reruns are byte-identical and triggers that
    depend on weather are testable offline.
    """
    digest = hashlib.sha256(f"{seed}|{day_key}|weather".encode("utf-8")).hexdigest()
    return "rain" if (int(digest[:8], 16) / 0xFFFFFFFF) < rain_probability else "clear"


def probability_roll(seed: int, day_key: str, event_id: str) -> float:
    """Deterministic per-event per-day probability draw in [0, 1).

    Keyed on (seed, day, event_id) instead of a shared RNG stream so the
    result never depends on template ordering or unrelated code changes.
    """
    digest = hashlib.sha256(f"{seed}|{day_key}|{event_id}".encode("utf-8")).hexdigest()
    return round(int(digest[:8], 16) / 0xFFFFFFFF, 6)


@dataclass(frozen=True)
class DayContext:
    """Everything a trigger condition may depend on for one simulated day."""

    day_key: str
    weather: str
    # Places that saw the slave or any NPC at some point during the day.
    visited_places: frozenset[str]
    # Predicate over a relationship_min block: True when at least one
    # slave-involving relationship edge meets every listed minimum.
    relationship_min_ok: Callable[[dict[str, Any]], bool]


class EventScheduler:
    """Trigger-honoring daily event scheduler.

    Every eligible template is evaluated independently each day; there is no
    list-index sequencing. One-shot templates (trigger.repeat absent or
    "once") fire at most once per world; "daily" templates re-roll each day.
    """

    def __init__(self, templates: list[dict[str, Any]], seed: int) -> None:
        self.templates = templates
        self.seed = seed

    def daily_roll(self, context: DayContext, fired_counts: dict[str, int]) -> list[dict[str, Any]]:
        fired: list[dict[str, Any]] = []
        for template in self.templates:
            event_id = template["event_id"]
            repeat = template.get("trigger", {}).get("repeat", "once")
            if fired_counts.get(event_id, 0) > 0 and repeat != "daily":
                continue
            if not self.conditions_met(template, context):
                continue
            probability = float(template.get("trigger", {}).get("probability_per_day", 1.0))
            if probability_roll(self.seed, context.day_key, event_id) >= probability:
                continue
            fired.append(template)
        return fired

    def conditions_met(self, template: dict[str, Any], context: DayContext) -> bool:
        trigger = template.get("trigger", {})
        date = trigger.get("date")
        if date is not None and context.day_key != date:
            return False
        date_gte = trigger.get("date_gte")
        if date_gte is not None and context.day_key < date_gte:
            return False
        date_lte = trigger.get("date_lte")
        if date_lte is not None and context.day_key > date_lte:
            return False
        weather = trigger.get("weather")
        if weather is not None and context.weather != weather:
            return False
        place_id = trigger.get("place_id")
        if place_id is not None and place_id not in context.visited_places:
            return False
        relationship_min = trigger.get("relationship_min")
        if relationship_min is not None and not context.relationship_min_ok(dict(relationship_min)):
            return False
        return True
