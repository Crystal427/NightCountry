from __future__ import annotations

import json
import random
from collections import Counter
from copy import deepcopy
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
from agent_world.runtime.scheduler import DayContext, EventScheduler, deterministic_weather
from agent_world.runtime.slave_schedule import (
    AMBIENT_INTERACTIONS_PER_DAY,
    SLAVE_TALKS_PER_DAY,
    TALK_MESSAGE,
    scheduled_place,
    talk_roll,
)
from agent_world.social.engine import SocialBrainEngine
from agent_world.tasks.registry import TaskRegistry
from agent_world.tools.registry import ToolRegistry
from agent_world.world.manager import WorldManager
from agent_world.world.secrets import SecretLedger


class RuntimeLoop:
    def __init__(self, project: ProjectConfig, llm: LLMAdapter | None = None, seed: int = 42) -> None:
        self.project = project
        self.seed = seed
        self.random = random.Random(seed)
        self.clock = SimClock.from_iso(project.system["sim_start_time"], project.system.get("tick_minutes", 15))
        self.master = MasterAgent()
        self.event_bus = EventBus()
        self.world = WorldManager(project.world, project.items)
        self.social = SocialBrainEngine(project.social_graph)
        self.scheduler = EventScheduler(project.events.get("event_templates", []), seed)
        self.secrets = SecretLedger.from_config(project.secrets)
        self.conflicts = {conflict["conflict_id"]: deepcopy(conflict) for conflict in project.world.get("initial_conflicts", [])}
        self.weather_log: dict[str, str] = {}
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
            "tasks_created": [],
            "secret_disclosures": [],
            "master_alerts": 0,
            "conflict_changes": [],
            "slave_moves": 0,
            "slave_autonomous_talks": 0,
            "slave_places_visited": set(),
        }
        # Per-day social aliveness bookkeeping (day_key -> value). Keyed by
        # day so counters roll over naturally at midnight and stay exact
        # across save/load cycles.
        self._day_interaction_counts: dict[str, int] = {}
        self._day_slave_talks: dict[str, int] = {}
        self._day_slave_bumps: dict[str, set[str]] = {}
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
        self._day_places = self._current_places()

    def _current_places(self) -> set[str]:
        return {npc.state.current_place_id for npc in self.npcs} | {self.slave_state.current_place_id}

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
        self._slave_autonomous_step()
        self._day_places |= self._current_places()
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
        day_key = self.clock.day_key
        if self.slave_state.current_place_id == npc.state.current_place_id:
            score = self.social.interaction_score(npc.state, self.slave_state, {"scene_mood": "public_busy"})
            # At most SLAVE_COLOCATION_BUMPS_PER_DAY familiarity bumps per
            # NPC->slave edge per day, so colocation alone cannot saturate
            # familiarity; trust still only moves through talks.
            bumped = self._day_slave_bumps.setdefault(day_key, set())
            if score >= 0.25 and npc.state.agent_id not in bumped:
                bumped.add(npc.state.agent_id)
                self.social.update_relationship(npc.state.agent_id, self.slave_state.agent_id, {"familiarity": 1}, self.clock.iso())
        if colocated and self._day_interaction_counts.get(day_key, 0) < AMBIENT_INTERACTIONS_PER_DAY:
            other = colocated[0]
            self._day_interaction_counts[day_key] = self._day_interaction_counts.get(day_key, 0) + 1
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

    def _slave_autonomous_step(self) -> None:
        day_key = self.clock.day_key
        hour = self.clock.hour
        self._slave_autonomous_move(day_key, hour)
        self._slave_autonomous_talk(day_key, hour)

    def _slave_autonomous_move(self, day_key: str, hour: int) -> None:
        target = scheduled_place(self.seed, day_key, hour)
        if target == self.slave_state.current_place_id:
            return
        previous = self.slave_state.current_place_id
        result = self.world.move(self.slave_state, target, self.flags, self.clock.iso())
        if not result.get("ok"):
            return
        self.metrics["slave_moves"] += 1
        self.metrics["slave_places_visited"].add(target)
        self.event_bus.emit(
            {
                "type": "slave.moved",
                "actor_id": self.slave_state.agent_id,
                "from": previous,
                "to": target,
                "sim_time": self.clock.iso(),
            }
        )

    def _slave_autonomous_talk(self, day_key: str, hour: int) -> None:
        if self._day_slave_talks.get(day_key, 0) >= SLAVE_TALKS_PER_DAY:
            return
        colocated = [npc for npc in self.npcs if npc.state.current_place_id == self.slave_state.current_place_id]
        for npc in colocated:
            if self._day_slave_talks.get(day_key, 0) >= SLAVE_TALKS_PER_DAY:
                break
            if not talk_roll(self.seed, day_key, hour, npc.state.agent_id):
                continue
            interaction = self._talk_interaction(npc, TALK_MESSAGE, autonomous=True)
            self._day_slave_talks[day_key] = self._day_slave_talks.get(day_key, 0) + 1
            self.metrics["slave_autonomous_talks"] += 1
            self.event_bus.emit(
                {
                    "type": "social.autonomous_talk",
                    "actor_id": self.slave_state.agent_id,
                    "target_id": npc.state.agent_id,
                    "sim_time": interaction["sim_time"],
                }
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
        self._trigger_daily_event(day_key)
        self.memory.reflect("slave.main", self.clock.iso())
        for npc in self.npcs[:8]:
            self.memory.reflect(npc.state.agent_id, self.clock.iso())

    def _relationship_min_ok(self, relationship_min: dict[str, Any]) -> bool:
        slave_id = self.slave_state.agent_id
        for (from_actor, to_actor), edge in self.social.edges.items():
            if slave_id not in (from_actor, to_actor):
                continue
            if all(float(edge.get(key, 0)) >= float(value) for key, value in relationship_min.items()):
                return True
        return False

    def _trigger_daily_event(self, day_key: str) -> None:
        weather = deterministic_weather(self.scheduler.seed, day_key)
        self.weather_log[day_key] = weather
        context = DayContext(
            day_key=day_key,
            weather=weather,
            visited_places=frozenset(self._day_places),
            relationship_min_ok=self._relationship_min_ok,
        )
        fired_counts = Counter(self.metrics["events_triggered"])
        for template in self.scheduler.daily_roll(context, fired_counts):
            self._fire_event(template, day_key, weather)
        self._day_places = self._current_places()

    def _fire_event(self, template: dict[str, Any], day_key: str, weather: str) -> None:
        sim_time = self.clock.iso()
        event_id = template["event_id"]
        event = {
            "type": "event.triggered",
            "event_id": event_id,
            "summary": template["summary"],
            "visible_to_slave": template.get("visible_to_slave", True),
            "sim_time": sim_time,
            "day_key": day_key,
            "trigger_context": {"weather": weather},
        }
        self.metrics["events_triggered"].append(event_id)
        self.event_bus.emit(event)
        effects = template.get("effects", {})
        for flag in effects.get("unlock_hints", []) + effects.get("unlock_flags", []) + effects.get("possible_unlock_flags", []):
            self.flags[flag] = True
        for place_id in effects.get("reveal_place", []):
            self._reveal_place(place_id)
        for task_name in effects.get("create_tasks", []):
            self._create_event_task(task_name, event_id)
        if effects.get("relationship_delta"):
            self._apply_relationship_delta(effects["relationship_delta"], event_id, sim_time)
        if effects.get("create_rumor"):
            actor_ids = [npc.state.agent_id for npc in self.npcs[:6]]
            self.event_bus.extend(self.social.propagate_rumor(actor_ids, sim_time, effects["create_rumor"]))
        if effects.get("spawn_item"):
            place_id = effects.get("spawn_place") or template.get("trigger", {}).get("place_id")
            if place_id and place_id in self.world.places:
                self.world.place_items.setdefault(place_id, []).append(self.world.inventory.clone_item(effects["spawn_item"]))
        if effects.get("master_alert"):
            audit = self.master.audit("event_master_alert", sim_time, {"event_id": event_id, "day_key": day_key})
            self.metrics["master_alerts"] += 1
            self.event_bus.emit({"type": "alert.master", **audit})
        if effects.get("conflict_id") and effects["conflict_id"] in self.conflicts:
            self._transition_conflict(effects["conflict_id"], effects.get("state", "triggered"), event_id, sim_time)
        if template.get("visible_to_slave", True):
            self.memory.write_candidate(
                self.slave_state.agent_id,
                {
                    "sim_time": sim_time,
                    "summary": f"Town event ({template.get('name', event_id)}): {template['summary']}",
                    "importance": float(effects.get("memory_importance", 0.5)),
                    "visibility": "public",
                    "tags": [event_id, template.get("category", "event")],
                },
            )

    def _reveal_place(self, place_id: str) -> None:
        place = self.world.places.get(place_id)
        if place is None:
            return
        for flag in (place.get("unlock_condition") or {}).get("required_flags", []):
            self.flags[flag] = True
        if place_id not in self.metrics["hidden_unlocks"]:
            self.metrics["hidden_unlocks"].append(place_id)

    def _create_event_task(self, task_name: str, event_id: str) -> None:
        # Unknown task names are config drift; validate_project + the test
        # suite keep effects.create_tasks resolvable against TaskRegistry.
        if task_name not in self.task_registry.tasks:
            return
        if any(entry.get("task_name") == task_name for entry in self.slave_state.todo_list):
            return
        spec = self.task_registry.get(task_name)
        self.slave_state.todo_list.append(
            {
                "task_name": task_name,
                "task_description": task_name.replace("_", " "),
                "priority": "event",
                "source_event": event_id,
                "interruptibility": spec.interruptibility,
            }
        )
        self.metrics["tasks_created"].append(task_name)
        self.event_bus.emit(
            {
                "type": "task.created",
                "actor_id": self.slave_state.agent_id,
                "task_name": task_name,
                "source_event_id": event_id,
                "sim_time": self.clock.iso(),
            }
        )

    def _strongest_slave_partner(self) -> str | None:
        slave_id = self.slave_state.agent_id
        candidates = []
        for npc in self.npcs:
            edge = self.social.edges.get((npc.state.agent_id, slave_id))
            if edge is not None:
                candidates.append((edge.get("familiarity", 0), npc.state.agent_id))
        if not candidates:
            return None
        return sorted(candidates, key=lambda item: (-item[0], item[1]))[0][1]

    def _apply_relationship_delta(self, delta: dict[str, Any], event_id: str, sim_time: str) -> None:
        partner = self._strongest_slave_partner()
        if partner is None:
            return
        slave_id = self.slave_state.agent_id
        before = deepcopy(self.social.relationship(partner, slave_id))
        self.social.update_relationship(partner, slave_id, dict(delta), sim_time)
        self.social.update_relationship(slave_id, partner, dict(delta), sim_time)
        self.event_bus.emit(
            {
                "type": "relationship.event_delta",
                "event_id": event_id,
                "from": partner,
                "to": slave_id,
                "delta": dict(delta),
                "before": before,
                "after": deepcopy(self.social.relationship(partner, slave_id)),
                "sim_time": sim_time,
            }
        )

    def _transition_conflict(self, conflict_id: str, new_state: str, event_id: str, sim_time: str) -> None:
        conflict = self.conflicts[conflict_id]
        previous = conflict.get("state")
        if previous == new_state:
            return
        conflict["state"] = new_state
        self.metrics["conflict_changes"].append(
            {"conflict_id": conflict_id, "from": previous, "to": new_state, "event_id": event_id, "sim_time": sim_time}
        )
        self.event_bus.emit(
            {
                "type": "conflict.state_changed",
                "conflict_id": conflict_id,
                "from": previous,
                "to": new_state,
                "event_id": event_id,
                "sim_time": sim_time,
            }
        )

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
        interaction = self._talk_interaction(target, message)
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

    def _talk_interaction(self, target: NpcAgent, message: str, autonomous: bool = False) -> dict[str, Any]:
        """Shared talk path for manual and autonomous (run-day) dialogue.

        Both callers get the same disclosure-gate evaluation, the same
        secret.disclosed / secret.withheld events, and the same
        trust/familiarity deltas from SocialBrainEngine.talk.
        """
        interaction = self.social.talk(self.slave_state, target, message, self.clock.iso(), self.llm)
        interaction["secret_disclosures"] = self._evaluate_secret_disclosures(target)
        if autonomous:
            interaction["autonomous"] = True
        self.memory.write_candidate(
            self.slave_state.agent_id,
            {
                "sim_time": self.clock.iso(),
                "summary": f"Talked with {target.profile['display_name']}: {message}",
                "importance": 0.52,
                "visibility": "private",
                "tags": [target.state.agent_id, "dialogue"],
            },
        )
        return interaction

    def _evaluate_secret_disclosures(self, target: NpcAgent) -> list[dict[str, Any]]:
        sim_time = self.clock.iso()
        slave_id = self.slave_state.agent_id
        target_id = target.state.agent_id
        disclosed_ids = {record["secret_id"] for record in self.metrics["secret_disclosures"]}
        edge = self.social.relationship(target_id, slave_id)
        records: list[dict[str, Any]] = []
        for secret in self.secrets.for_holder(target_id):
            if secret.secret_id in disclosed_ids:
                continue
            verdict = self.secrets.evaluate(secret, edge, self.flags)
            record = {
                "secret_id": secret.secret_id,
                "holder_id": target_id,
                "mode": verdict["mode"],
                "reason": verdict["reason"],
                "conditions": secret.disclosure_conditions(),
                "sim_time": sim_time,
            }
            if verdict["allow"]:
                self.metrics["secret_disclosures"].append({**record, "summary": secret.summary})
                self.event_bus.emit({"type": "secret.disclosed", **record})
                self.memory.write_candidate(
                    slave_id,
                    {
                        "sim_time": sim_time,
                        "summary": f"{target.profile['display_name']} disclosed a private matter: {secret.summary}",
                        "importance": 0.72,
                        "visibility": secret.visibility,
                        "tags": [secret.secret_id, "secret", target_id],
                    },
                )
            else:
                self.event_bus.emit({"type": "secret.withheld", **record})
            records.append(record)
        return records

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
            "task_created_count": len(self.metrics["tasks_created"]),
            "secret_disclosure_count": len(self.metrics["secret_disclosures"]),
            "master_alert_count": self.metrics["master_alerts"],
            "conflict_change_count": len(self.metrics["conflict_changes"]),
            "inventory_count": len(self.slave_state.inventory),
            "slave_move_count": self.metrics["slave_moves"],
            "slave_autonomous_talk_count": self.metrics["slave_autonomous_talks"],
            "slave_place_visit_count": len(self.metrics["slave_places_visited"]),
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
            "conflicts": list(self.conflicts.values()),
            "weather_log": self.weather_log,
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
                "slave_places_visited": sorted(self.metrics["slave_places_visited"]),
            },
            "day_interaction_counts": dict(self._day_interaction_counts),
            "day_slave_talks": dict(self._day_slave_talks),
            "day_slave_bumps": {day: sorted(npc_ids) for day, npc_ids in self._day_slave_bumps.items()},
            "slave": self.slave_state.to_dict(),
            "npcs": {npc.state.agent_id: npc.state.to_dict() for npc in self.npcs},
            "relationships": list(self.social.edges.values()),
            "relationship_changes": self.social.relationship_changes,
            "interactions": self.social.interactions,
            "rumors": {key: rumor.__dict__ for key, rumor in self.social.rumors.items()},
            "events": self.event_bus.events,
            "place_items": self.world.place_items,
            "object_history": self.world.object_history,
            "weather_log": self.weather_log,
            "conflicts": list(self.conflicts.values()),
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
        self.metrics["slave_places_visited"] = set(metrics.get("slave_places_visited", []))
        self._day_interaction_counts = dict(snapshot.get("day_interaction_counts", {}))
        self._day_slave_talks = dict(snapshot.get("day_slave_talks", {}))
        self._day_slave_bumps = {day: set(npc_ids) for day, npc_ids in snapshot.get("day_slave_bumps", {}).items()}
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
        self.weather_log = snapshot.get("weather_log", {})
        for conflict in snapshot.get("conflicts", []):
            if conflict.get("conflict_id") in self.conflicts:
                self.conflicts[conflict["conflict_id"]] = deepcopy(conflict)
        self._day_places = self._current_places()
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
