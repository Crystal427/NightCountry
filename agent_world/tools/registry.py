from __future__ import annotations


class ToolRegistry:
    def __init__(self) -> None:
        self.tools: set[str] = {
            "world.observe",
            "world.move",
            "world.take",
            "world.use_object",
            "world.render_ascii",
            "social.talk",
            "social.update_relationship",
            "social.check_disclosure",
            "social.create_rumor",
            "memory.recall",
            "memory.write_candidate",
            "memory.commit",
            "memory.reflect",
            "state.sleep",
            "state.eat",
            "state.drink",
            "state.rest",
            "file.read",
            "file.write",
            "web.search",
            "config.validate",
            "plugin.list",
        }

    def allowed(self, tool_name: str, actor_id: str) -> bool:
        if tool_name.startswith("config.") and actor_id != "master.world":
            return False
        return tool_name in self.tools
