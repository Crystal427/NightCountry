from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from typing import Any

from agent_world.agents.base import AgentState
from agent_world.agents.npc import NpcAgent
from agent_world.llm.adapter import LLMAdapter


def clamp(value: int | float, minimum: int, maximum: int) -> int:
    return int(max(minimum, min(maximum, round(value))))


@dataclass
class Rumor:
    rumor_id: str
    content_public: str
    known_by: list[str]
    credibility: float = 0.58
    novelty: float = 0.72


class SocialBrainEngine:
    def __init__(self, social_graph: dict[str, Any]) -> None:
        self.edges: dict[tuple[str, str], dict[str, Any]] = {}
        for edge in social_graph.get("edges", []):
            self.edges[(edge["from"], edge["to"])] = deepcopy(edge)
        self.relationship_changes: list[dict[str, Any]] = []
        self.interactions: list[dict[str, Any]] = []
        self.rumors: dict[str, Rumor] = {
            "rumor.lighthouse_shadow": Rumor(
                rumor_id="rumor.lighthouse_shadow",
                content_public="Town App says a shadow moved inside the old lighthouse.",
                known_by=["npc.mei"],
            ),
            "rumor.lighthouse_meeting_arguments": Rumor(
                rumor_id="rumor.lighthouse_meeting_arguments",
                content_public="Arguments at the lighthouse demolition briefing split the town.",
                known_by=["npc.shizune"],
            ),
        }

    def relationship(self, from_actor: str, to_actor: str) -> dict[str, Any]:
        key = (from_actor, to_actor)
        if key not in self.edges:
            self.edges[key] = {
                "from": from_actor,
                "to": to_actor,
                "affinity": 0,
                "trust": 15,
                "familiarity": 0,
                "obligation": 0,
                "rivalry": 0,
                "respect": 10,
                "disclosure_level": 1,
                "last_interaction": None,
                "relationship_tags": ["new_acquaintance"],
            }
        return self.edges[key]

    def update_relationship(self, from_actor: str, to_actor: str, patch: dict[str, int], sim_time: str) -> dict[str, Any]:
        edge = self.relationship(from_actor, to_actor)
        before = deepcopy(edge)
        for key, delta in patch.items():
            if key in {"affinity", "obligation"}:
                edge[key] = clamp(edge.get(key, 0) + delta, -100, 100)
            elif key in {"trust", "familiarity", "rivalry", "respect"}:
                edge[key] = clamp(edge.get(key, 0) + delta, 0, 100)
        edge["disclosure_level"] = clamp(
            1 + edge.get("trust", 0) // 25 + edge.get("familiarity", 0) // 35,
            0,
            5,
        )
        edge["last_interaction"] = sim_time
        change = {"from": from_actor, "to": to_actor, "before": before, "after": deepcopy(edge), "sim_time": sim_time}
        if before != edge:
            self.relationship_changes.append(change)
        return edge

    def interaction_score(self, a: AgentState, b: AgentState, context: dict[str, Any] | None = None) -> float:
        relation = self.relationship(a.agent_id, b.agent_id)
        same_place = a.current_place_id == b.current_place_id
        proximity = 1.0 if same_place else 0.2
        relationship_pull = (
            0.35 * ((relation.get("affinity", 0) + 100) / 200)
            + 0.25 * (relation.get("familiarity", 0) / 100)
            + 0.20 * (relation.get("trust", 0) / 100)
            + 0.10 * (abs(relation.get("obligation", 0)) / 100)
            + 0.10 * (relation.get("rivalry", 0) / 100)
        )
        fatigue_penalty = max(0, 40 - a.energy_score) / 100
        public_bonus = 0.08 if (context or {}).get("scene_mood") == "public_busy" else 0
        score = 0.22 * proximity + 0.14 * relationship_pull + 0.10 + public_bonus - 0.10 * fatigue_penalty
        return round(max(0.0, min(1.0, score)), 3)

    def disclosure_gate(
        self,
        actor_id: str,
        target_id: str,
        privacy_level: int,
        context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        relation = self.relationship(actor_id, target_id)
        allowed = (
            relation.get("disclosure_level", 0) >= privacy_level
            and relation.get("trust", 0) >= max(20, privacy_level * 14)
            and relation.get("familiarity", 0) >= max(10, privacy_level * 10)
            and (context or {}).get("is_appropriate_place", True)
        )
        if allowed:
            mode = "full" if privacy_level <= 3 else "partial"
            text = "Disclosure permitted with gradual framing."
        elif privacy_level <= 2:
            mode = "hint"
            text = "Low-level personal context can be answered cautiously."
            allowed = True
        else:
            mode = "deflect"
            text = "Boundary risk is too high; offer a public or vague answer."
        return {"allow": allowed, "mode": mode, "reason": text, "relationship": deepcopy(relation)}

    def talk(
        self,
        actor: AgentState,
        target: NpcAgent,
        message: str,
        sim_time: str,
        llm: LLMAdapter,
    ) -> dict[str, Any]:
        gate = self.disclosure_gate(target.state.agent_id, actor.agent_id, 2, {"is_appropriate_place": True})
        reply = llm.complete(
            system_prompt=f"You are {target.profile['display_name']}. Keep reply in character and respect disclosure gate.",
            user_prompt=f"{actor.agent_id}: {message}\nGate: {gate['mode']}",
            metadata={"agent_id": target.profile["id"], "scenario": "npc_dialogue"},
        )
        self.update_relationship(target.state.agent_id, actor.agent_id, {"familiarity": 3, "affinity": 2, "trust": 1}, sim_time)
        self.update_relationship(actor.agent_id, target.state.agent_id, {"familiarity": 2, "affinity": 1}, sim_time)
        interaction = {
            "type": "dialogue.message",
            "actor_id": actor.agent_id,
            "target_id": target.state.agent_id,
            "message": message,
            "reply": reply.text,
            "sim_time": sim_time,
            "disclosure": gate,
        }
        self.interactions.append(interaction)
        return interaction

    def propagate_rumor(self, actor_ids: list[str], sim_time: str, rumor_id: str = "rumor.lighthouse_shadow") -> list[dict[str, Any]]:
        events: list[dict[str, Any]] = []
        if rumor_id not in self.rumors:
            return events
        rumor = self.rumors[rumor_id]
        for actor_id in actor_ids:
            if actor_id not in rumor.known_by and len(rumor.known_by) < 6:
                rumor.known_by.append(actor_id)
                events.append(
                    {
                        "type": "rumor.spread",
                        "rumor_id": rumor.rumor_id,
                        "actor_id": actor_id,
                        "known_by_count": len(rumor.known_by),
                        "sim_time": sim_time,
                    }
                )
        return events

    def export(self) -> dict[str, Any]:
        return {
            "relationships": list(self.edges.values()),
            "relationship_changes": self.relationship_changes,
            "interactions": self.interactions,
            "rumors": {key: rumor.__dict__ for key, rumor in self.rumors.items()},
        }
