from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

from agent_world.agents.base import Action, AgentState, ScheduleBlock
from agent_world.agents.master import MasterAgent
from agent_world.agents.npc import NpcAgent
from agent_world.agents.npc_tiers import NpcTierPolicy
from agent_world.agents.slave import SlaveAgent
from agent_world.config.loader import ProjectConfig, load_project
from agent_world.llm.adapter import LLMAdapter
from agent_world.llm.mock_adapter import MockLLMAdapter
from agent_world.memory.file_memory import FileMemoryStore
from agent_world.runtime.clock import SimClock
from agent_world.runtime.event_bus import EventBus
from agent_world.social.engine import SocialBrainEngine
from agent_world.tasks.registry import TaskRegistry
from agent_world.tools.registry import ToolRegistry
from agent_world.world.manager import WorldManager


class RuntimeLoop:
    def __init__(self, project: ProjectConfig, llm: LLMAdapter | None = None, seed: int = 42) -> None:
        self.project = project
        self.random = random.Random(seed)
        self.clock = SimClock.from_iso(project.system["sim_start_time"], project.system.get("tick_minutes", 15))
        self.master = MasterAgent()
        self.event_bus = EventBus()
        self.world = WorldManager(project.world, project.items)
        self.social = SocialBrainEngine(project.social_graph)
        self.memory = FileMemoryStore(project.system.get("paths", {}).get("memory_root", "runtime_data/memory"))
        self.task_registry = TaskRegistry()
        self.tool_registry = ToolRegistry()
        self.llm = llm or MockLLMAdapter()
        self.flags: dict[str, Any] = {}
        self.metrics: dict[str, Any] = {
            "ticks": 0,
            "days_run": 0,
            "npc_moves": set(),
            "events_triggered": [],
            "hidden_unlocks": [],
        }
        self.slave_state = AgentState(
            agent_id="slave.main",
            agent_type="slave",
            sim_tier="full_persona",
            current_place_id="place.player_home.room",
            inventory=[],
        )
        for item in project.items.get("starting_inventory", []):
            if item["actor_id"] == "slave.main":
                self.world.inventory.add(
                    self.slave_state.inventory,
                    self.world.inventory.clone_item(item["item_id"], item.get("quantity", 1)),
                    item.get("quantity", 1),
                )
        self.slave = SlaveAgent(self.slave_state)
        self.npcs = [NpcAgent.from_profile(profile) for profile in project.npc_roster["npcs"]]
        self.npc_policy = NpcTierPolicy()

    @classmethod
    def from_config(
        cls,
        config_path: str | Path = "configs/system_config.default.json",
        seed: int = 42,
        llm: LLMAdapter | None = None,
    ) -> "RuntimeLoop":
        return cls(load_project(config_path), llm=llm, seed=seed)

    @classmethod
    def load_or_create(
        cls,
        config_path: str | Path = "configs/system_config.default.json",
        state_path: str | Path = "runtime_data/state/latest.json",
        seed: int = 42,
        llm: LLMAdapter | None = None,
    ) -> "RuntimeLoop":
        runtime = cls.from_config(config_path, seed=seed, llm=llm)
        state_path = Path(state_path)
        if state_path.exists():
            runtime.apply_snapshot(json.loads(state_path.read_text(encoding="utf-8")))
        return runtime

    def tick(self, minutes: int | None = None) -> dict[str, Any]:
        minutes = minutes or self.clock.tick_minutes
        previous_day = self.clock.day_key
        self.clock.advance(minutes)
        self.metrics["ticks"] += 1
        self.slave_state.tick_needs(minutes, sleeping=False)
        self._tick_npcs()
        if self.clock.day_key != previous_day:
            self.day_end(previous_day)
        if self.clock.current.minute == 0:
            self.master_tick()
        return self.summary()

    def _tick_npcs(self) -> None:
        visible_places = [place["place_id"] for place in self.project.world["places"] if place.get("visible_to_slave", True)]
        for npc in self.npcs:
            if not self.npc_policy.should_tick(npc, self.metrics["ticks"]):
                continue
            previous = npc.state.current_place_id
            target = self.npc_policy.choose_place(npc, self.clock.hour, visible_places)
            if target != previous:
                npc.state.current_place_id = target
                self.metrics["npc_moves"].add(npc.state.agent_id)
                self.event_bus.emit(
                    {
                        "type": "npc.moved",
                        "actor_id": npc.state.agent_id,
                        "from": previous,
                        "to": target,
                        "sim_time": self.clock.iso(),
                    }
                )
            self._maybe_socialize(npc)

    def _maybe_socialize(self, npc: NpcAgent) -> None:
        colocated = [other for other in self.npcs if other is not npc and other.state.current_place_id == npc.state.current_place_id]
        if self.slave_state.current_place_id == npc.state.current_place_id:
            score = self.social.interaction_score(npc.state, self.slave_state, {"scene_mood": "public_busy"})
            if score >= 0.25:
                self.social.update_relationship(npc.state.agent_id, self.slave_state.agent_id, {"familiarity": 1}, self.clock.iso())
        if colocated and len(self.social.interactions) < 12:
            other = colocated[0]
            self.social.update_relationship(npc.state.agent_id, other.state.agent_id, {"familiarity": 1, "affinity": 1}, self.clock.iso())
            event = {
                "type": "social.interaction",
                "actor_id": npc.state.agent_id,
                "target_id": other.state.agent_id,
                "sim_time": self.clock.iso(),
                "summary": "A short town-life interaction occurred during routine movement.",
            }
            self.social.interactions.append(event)
            self.event_bus.emit(event)
            self.memory.write_candidate(
                npc.state.agent_id,
                {
                    "sim_time": event["sim_time"],
                    "summary": f"Town interaction with {other.profile['display_name']} at {npc.state.current_place_id}.",
                    "importance": 0.45,
                    "visibility": "private",
                    "tags": ["social", other.state.agent_id],
                },
            )

    def master_tick(self) -> None:
        text = self.llm.complete(
            "MasterAgent controls hidden arbitration and audit only.",
            "Run deterministic hourly world tick.",
            {"scenario": "master_tick", "agent_id": "master.world"},
        ).text
        audit = self.master.audit("hourly_tick", self.clock.iso(), {"narration": text})
        self.event_bus.emit({"type": "audit.master", **audit})

    def day_end(self, day_key: str) -> None:
        self.metrics["days_run"] += 1
        self._trigger_daily_event()
        self.memory.reflect("slave.main", self.clock.iso())
        for npc in self.npcs[:8]:
            self.memory.reflect(npc.state.agent_id, self.clock.iso())

    def _trigger_daily_event(self) -> None:
        index = len(self.metrics["events_triggered"])
        templates = self.project.events["event_templates"]
        if index >= len(templates):
            return
        template = templates[index]
        event = {
            "type": "event.triggered",
            "event_id": template["event_id"],
            "summary": template["summary"],
            "visible_to_slave": template.get("visible_to_slave", True),
            "sim_time": self.clock.iso(),
        }
        self.metrics["events_triggered"].append(template["event_id"])
        self.event_bus.emit(event)
        effects = template.get("effects", {})
        for flag in effects.get("unlock_hints", []) + effects.get("unlock_flags", []) + effects.get("possible_unlock_flags", []):
            self.flags[flag] = True
        if template["event_id"] in {"event.town_app_lighthouse_shadow", "event.library_rain_leak"}:
            self.flags["flag.old_lighthouse_visible"] = True
            self.metrics["hidden_unlocks"].append("place.old_lighthouse")
        if effects.get("create_rumor"):
            actor_ids = [npc.state.agent_id for npc in self.npcs[:6]]
            self.event_bus.extend(self.social.propagate_rumor(actor_ids, self.clock.iso()))
        if effects.get("spawn_item"):
            self.world.place_items.setdefault("place.seawall", []).append(self.world.inventory.clone_item(effects["spawn_item"]))

    def run_days(self, days: int) -> dict[str, Any]:
        start_day = self.clock.current.date()
        while (self.clock.current.date() - start_day).days < days:
            self.tick()
        return self.summary()

    def observe(self) -> dict[str, Any]:
        return self.world.observe(self.slave_state, self.npcs, self.flags, self.clock.iso())

    def move(self, target: str) -> dict[str, Any]:
        return self.world.move(self.slave_state, target, self.flags, self.clock.iso())

    def take(self, item_id: str) -> dict[str, Any]:
        return self.world.take(self.slave_state, item_id, self.clock.iso())

    def use_object(self, object_id: str) -> dict[str, Any]:
        return self.world.use_object(self.slave_state, object_id, self.clock.iso())

    def talk(self, target_id: str, message: str) -> dict[str, Any]:
        target = self.get_npc(target_id)
        interaction = self.social.talk(self.slave_state, target, message, self.clock.iso(), self.llm)
        self.memory.write_candidate(
            self.slave_state.agent_id,
            {
                "sim_time": self.clock.iso(),
                "summary": f"Talked with {target.profile['display_name']}: {message}",
                "importance": 0.52,
                "visibility": "private",
                "tags": [target_id, "dialogue"],
            },
        )
        return {
            "ok": True,
            "tool_name": "social.talk",
            "actor_id": self.slave_state.agent_id,
            "sim_time": self.clock.iso(),
            "result": interaction,
            "state_patch": {},
            "events": [interaction],
            "audit": [],
        }

    def get_npc(self, target_id: str) -> NpcAgent:
        for npc in self.npcs:
            if npc.state.agent_id == target_id:
                return npc
        raise KeyError(target_id)

    def summary(self) -> dict[str, Any]:
        return {
            "sim_time": self.clock.iso(),
            "days_run": self.metrics["days_run"],
            "npc_moved_count": len(self.metrics["npc_moves"]),
            "social_interaction_count": len(self.social.interactions),
            "relationship_change_count": len(self.social.relationship_changes),
            "event_trigger_count": len(self.metrics["events_triggered"]),
            "rumor_max_known_by": max((len(r.known_by) for r in self.social.rumors.values()), default=0),
            "hidden_unlocks": sorted(set(self.metrics["hidden_unlocks"])),
            "inventory_count": len(self.slave_state.inventory),
        }

    def export_state(self, out_path: str | Path) -> dict[str, Any]:
        state = {
            "world": {"flags": self.flags, "object_history": self.world.object_history},
            "slave": self.slave_state.to_dict(),
            "npcs": [npc.state.to_dict() for npc in self.npcs],
            "memory": {"root": str(self.memory.root), "recall_sample": self.memory.recall("slave.main", "Talked dialogue")},
            "relationships": self.social.export()["relationships"],
            "events": self.event_bus.events,
            "inventory": self.slave_state.inventory,
            "summary": self.summary(),
        }
        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
        return state

    def snapshot(self) -> dict[str, Any]:
        return {
            "sim_time": self.clock.iso(),
            "flags": self.flags,
            "metrics": {
                **self.metrics,
                "npc_moves": sorted(self.metrics["npc_moves"]),
            },
            "slave": self.slave_state.to_dict(),
            "npcs": {npc.state.agent_id: npc.state.to_dict() for npc in self.npcs},
            "relationships": list(self.social.edges.values()),
            "relationship_changes": self.social.relationship_changes,
            "interactions": self.social.interactions,
            "rumors": {key: rumor.__dict__ for key, rumor in self.social.rumors.items()},
            "events": self.event_bus.events,
            "place_items": self.world.place_items,
            "object_history": self.world.object_history,
        }

    def save_latest(self, state_path: str | Path = "runtime_data/state/latest.json") -> None:
        state_path = Path(state_path)
        state_path.parent.mkdir(parents=True, exist_ok=True)
        state_path.write_text(json.dumps(self.snapshot(), ensure_ascii=False, indent=2), encoding="utf-8")

    def apply_snapshot(self, snapshot: dict[str, Any]) -> None:
        self.clock = SimClock.from_iso(snapshot.get("sim_time", self.clock.iso()), self.clock.tick_minutes)
        self.flags = snapshot.get("flags", {})
        metrics = snapshot.get("metrics", {})
        self.metrics.update(metrics)
        self.metrics["npc_moves"] = set(metrics.get("npc_moves", []))
        slave = snapshot.get("slave", {})
        _restore_agent_state(self.slave_state, slave)
        npc_states = snapshot.get("npcs", {})
        for npc in self.npcs:
            state = npc_states.get(npc.state.agent_id, {})
            _restore_agent_state(npc.state, state)
        self.social.edges = {(edge["from"], edge["to"]): edge for edge in snapshot.get("relationships", self.social.edges.values())}
        self.social.relationship_changes = snapshot.get("relationship_changes", [])
        self.social.interactions = snapshot.get("interactions", [])
        for key, rumor in snapshot.get("rumors", {}).items():
            if key in self.social.rumors:
                self.social.rumors[key].known_by = rumor.get("known_by", self.social.rumors[key].known_by)
        self.event_bus.events = snapshot.get("events", [])
        self.world.place_items = snapshot.get("place_items", self.world.place_items)
        self.world.object_history = snapshot.get("object_history", {})
        for object_id, history in self.world.object_history.items():
            for place in self.world.places.values():
                objects = place.get("objects") or {}
                if object_id in objects:
                    objects[object_id]["interactive_history"] = history


def _restore_agent_state(state: AgentState, payload: dict[str, Any]) -> None:
    if not payload:
        return
    for key in (
        "current_place_id",
        "energy_score",
        "hunger_score",
        "hydration_score",
        "mood",
        "mood_text",
        "fatigue_tags",
        "inventory",
        "todo_list",
        "relationship_refs",
        "flags",
        "pending_messages",
        "interrupted_action",
    ):
        if key in payload:
            setattr(state, key, payload[key])
    if "current_action" in payload:
        raw_action = payload["current_action"]
        state.current_action = Action(**raw_action) if isinstance(raw_action, dict) else None
    if "today_schedule" in payload:
        state.today_schedule = [
            ScheduleBlock(**block) if isinstance(block, dict) else block
            for block in payload["today_schedule"]
        ]
