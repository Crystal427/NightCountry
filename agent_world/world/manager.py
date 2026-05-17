from __future__ import annotations

from copy import deepcopy
from typing import Any

from agent_world.agents.base import AgentState, make_tool_result
from agent_world.agents.npc import NpcAgent
from agent_world.world.ascii_space import AsciiSpace, Coordinate
from agent_world.world.inventory import InventoryManager


class VisibilityPolicy:
    def __init__(self, places: dict[str, dict[str, Any]]) -> None:
        self.places = places

    def can_see_place(self, actor: AgentState | str, place_id: str, flags: dict[str, Any] | None = None) -> bool:
        actor_id = actor if isinstance(actor, str) else actor.agent_id
        if actor_id == "master.world":
            return True
        place = self.places[place_id]
        if place.get("visible_to_slave") is True:
            return True
        flags = flags or {}
        condition = place.get("unlock_condition") or {}
        for flag in condition.get("required_flags", []):
            if flags.get(flag):
                return True
        return False

    def visible_places(self, actor: AgentState, flags: dict[str, Any]) -> list[dict[str, Any]]:
        return [place for place in self.places.values() if self.can_see_place(actor, place["place_id"], flags)]


class WorldManager:
    def __init__(self, world_config: dict[str, Any], item_catalog: dict[str, Any]) -> None:
        self.world_config = world_config
        self.space = AsciiSpace(world_config["ascii_map"]["rows"])
        self.places = {place["place_id"]: deepcopy(place) for place in world_config["places"]}
        self.visibility = VisibilityPolicy(self.places)
        self.inventory = InventoryManager(item_catalog)
        self.place_items: dict[str, list[dict[str, Any]]] = {
            "place.beach": [self.inventory.clone_item("item.star_shell")],
            "place.station": [self.inventory.clone_item("item.old_station_ticket")],
        }
        self.object_history: dict[str, list[dict[str, Any]]] = {}

    def place_coordinate(self, place_id: str) -> Coordinate | None:
        raw = self.places[place_id].get("coordinates")
        if not raw:
            return None
        return self.space.parse_coordinate(raw)

    def render(self, actor: AgentState, npcs: list[NpcAgent], flags: dict[str, Any]) -> str:
        overlays: dict[tuple[int, int], str] = {}
        overlaps: dict[str, list[str]] = {}
        hidden: list[Coordinate] = []
        for place in self.places.values():
            coord = self.place_coordinate(place["place_id"])
            if coord and not self.visibility.can_see_place(actor, place["place_id"], flags):
                hidden.append(coord)
        for npc in npcs:
            if self.visibility.can_see_place(actor, npc.state.current_place_id, flags):
                coord = self.place_coordinate(npc.state.current_place_id)
                if coord:
                    overlays[(coord.row, coord.col)] = npc.symbol
                    overlaps.setdefault(f"{chr(65 + coord.row)}{coord.col:02d}", []).append(npc.profile["display_name"])
        actor_coord = self.place_coordinate(actor.current_place_id)
        if actor_coord:
            overlays[(actor_coord.row, actor_coord.col)] = "@"
            overlaps.setdefault(f"{chr(65 + actor_coord.row)}{actor_coord.col:02d}", []).append(actor.agent_id)
        rendered = self.space.render(overlays, hidden)
        overlap_lines = [f"{coord}: {', '.join(labels)}" for coord, labels in sorted(overlaps.items()) if len(labels) > 1]
        if overlap_lines:
            rendered += "\n\nOverlaps:\n" + "\n".join(overlap_lines)
        return rendered

    def observe(self, actor: AgentState, npcs: list[NpcAgent], flags: dict[str, Any], sim_time: str) -> dict[str, Any]:
        place = self.places[actor.current_place_id]
        if not self.visibility.can_see_place(actor, actor.current_place_id, flags):
            return make_tool_result(
                False,
                "world.observe",
                actor.agent_id,
                sim_time,
                error={"code": "BLOCKED_BY_VISIBILITY", "message": "Current place is hidden.", "retryable": False},
            )
        present_npcs = [
            {"id": npc.profile["id"], "display_name": npc.profile["display_name"], "sim_tier": npc.state.sim_tier}
            for npc in npcs
            if npc.state.current_place_id == actor.current_place_id
        ]
        visible_objects = [
            value
            for value in (place.get("objects") or {}).values()
            if value.get("visible_to_slave", True) or actor.agent_id == "master.world"
        ]
        return make_tool_result(
            True,
            "world.observe",
            actor.agent_id,
            sim_time,
            {
                "place_id": place["place_id"],
                "name": place["name"],
                "description": place["description"],
                "scene_mood": place.get("scene_mood"),
                "objects": visible_objects,
                "items": self.place_items.get(place["place_id"], []),
                "npcs": present_npcs,
                "ascii": self.render(actor, npcs, flags),
            },
        )

    def move(self, actor: AgentState, target_place_id: str, flags: dict[str, Any], sim_time: str) -> dict[str, Any]:
        if target_place_id not in self.places:
            return make_tool_result(
                False,
                "world.move",
                actor.agent_id,
                sim_time,
                error={"code": "UNKNOWN_PLACE", "message": target_place_id, "retryable": False},
            )
        if not self.visibility.can_see_place(actor, target_place_id, flags):
            return make_tool_result(
                False,
                "world.move",
                actor.agent_id,
                sim_time,
                error={
                    "code": "BLOCKED_BY_VISIBILITY",
                    "message": "The target place is not visible to this actor yet.",
                    "retryable": False,
                },
            )
        previous = actor.current_place_id
        actor.current_place_id = target_place_id
        actor.energy_score = max(0, actor.energy_score - 1)
        return make_tool_result(
            True,
            "world.move",
            actor.agent_id,
            sim_time,
            {"from": previous, "to": target_place_id, "place_name": self.places[target_place_id]["name"]},
            {"current_place_id": target_place_id, "energy_score": actor.energy_score},
            [{"type": "actor.moved", "actor_id": actor.agent_id, "from": previous, "to": target_place_id}],
        )

    def take(self, actor: AgentState, item_id: str, sim_time: str) -> dict[str, Any]:
        items = self.place_items.get(actor.current_place_id, [])
        for index, item in enumerate(items):
            if item["item_id"] == item_id:
                self.inventory.add(actor.inventory, item, int(item.get("quantity", 1)))
                del items[index]
                return make_tool_result(
                    True,
                    "world.take",
                    actor.agent_id,
                    sim_time,
                    {"item_id": item_id, "message": f"You picked up {item['name']}."},
                    {"inventory": actor.inventory},
                    [{"type": "item.taken", "actor_id": actor.agent_id, "item_id": item_id}],
                )
        return make_tool_result(
            False,
            "world.take",
            actor.agent_id,
            sim_time,
            error={"code": "ITEM_NOT_VISIBLE", "message": "The item is not visible here.", "retryable": False},
        )

    def use_object(self, actor: AgentState, object_id: str, sim_time: str) -> dict[str, Any]:
        place = self.places[actor.current_place_id]
        objects = place.get("objects") or {}
        if object_id not in objects or not objects[object_id].get("visible_to_slave", True):
            return make_tool_result(
                False,
                "world.use_object",
                actor.agent_id,
                sim_time,
                error={"code": "OBJECT_NOT_VISIBLE", "message": "The object is not visible here.", "retryable": False},
            )
        entry = {"actor_id": actor.agent_id, "sim_time": sim_time, "object_id": object_id}
        objects[object_id].setdefault("interactive_history", []).append(entry)
        self.object_history.setdefault(object_id, []).append(entry)
        events = [{"type": "object.used", "actor_id": actor.agent_id, "object_id": object_id}]
        return make_tool_result(
            True,
            "world.use_object",
            actor.agent_id,
            sim_time,
            {"object_id": object_id, "message": f"You inspect {objects[object_id]['name']}."},
            {"interactive_history": objects[object_id]["interactive_history"]},
            events,
        )
