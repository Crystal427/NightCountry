from __future__ import annotations

from typing import Any

from .adapter import LLMResponse


class MockLLMAdapter:
    def complete(self, system_prompt: str, user_prompt: str, metadata: dict[str, Any] | None = None) -> LLMResponse:
        metadata = metadata or {}
        agent_id = metadata.get("agent_id", "agent")
        scenario = metadata.get("scenario", "default")
        if scenario == "master_tick":
            text = "Master audit: deterministic rules advanced the town without exposing hidden lore."
        elif scenario == "slave_action":
            text = "I keep to the visible facts, then choose a reversible world action."
        elif scenario == "npc_dialogue":
            text = f"{agent_id}: 我会先回应眼前能说的部分，私密的事等我们更熟再谈。"
        else:
            text = f"{agent_id}: deterministic mock narration."
        return LLMResponse(text=text, raw={"mock": True, "metadata": metadata})
