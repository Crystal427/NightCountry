from __future__ import annotations

from .base import Action, AgentState


class SlaveAgent:
    def __init__(self, state: AgentState) -> None:
        self.state = state

    def receive_user_message(self, message: str) -> str:
        current = self.state.current_action
        if not current:
            self.state.current_action = Action(
                action_id="act.dialogue.user",
                actor_id=self.state.agent_id,
                type="talk",
                description="User-started dialogue.",
            )
            return "started_dialogue"
        if current.interruptibility == "interruptible":
            self.state.interrupted_action = current.__dict__.copy()
            self.state.current_action = Action(
                action_id="act.dialogue.interrupt",
                actor_id=self.state.agent_id,
                type="talk",
                description="Dialogue after interrupting current task.",
            )
            return "interrupted"
        self.state.pending_messages.append({"from": "user", "message": message})
        return "pending"

    def finish_dialogue(self) -> None:
        if self.state.interrupted_action:
            self.state.todo_list.append(
                {
                    "task_name": "revise_schedule",
                    "task_description": "Reconsider interrupted action after user dialogue.",
                    "interrupted_action": self.state.interrupted_action,
                }
            )
        self.state.current_action = None
