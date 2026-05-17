from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from agent_world.agents.base import Action, AgentState
from agent_world.agents.slave import SlaveAgent
from agent_world.config.loader import load_project
from agent_world.memory.file_memory import FileMemoryStore, can_read_memory
from agent_world.runtime.loop import RuntimeLoop


class AgentSocialMemoryTests(unittest.TestCase):
    def test_agent_needs_decay_sleep_and_rest_insert(self) -> None:
        state = AgentState("slave.main", "slave", "full_persona", "place.player_home.room", energy_score=31)
        state.tick_needs(60)
        self.assertLess(state.energy_score, 31)
        self.assertTrue(any(task["task_name"] == "rest" for task in state.todo_list))
        state.tick_needs(60, sleeping=True)
        self.assertGreater(state.energy_score, 28)

    def test_dialogue_interrupt_and_pending_paths(self) -> None:
        state = AgentState("slave.main", "slave", "full_persona", "place.player_home.room")
        slave = SlaveAgent(state)
        state.current_action = Action("act.study", state.agent_id, "study", "Study", interruptibility="interruptible")
        self.assertEqual(slave.receive_user_message("hello"), "interrupted")
        self.assertIsNotNone(state.interrupted_action)
        slave.finish_dialogue()
        self.assertTrue(any(task["task_name"] == "revise_schedule" for task in state.todo_list))
        state.current_action = Action("act.critical", state.agent_id, "move", "Emergency", interruptibility="critical")
        self.assertEqual(slave.receive_user_message("wait"), "pending")
        self.assertEqual(len(state.pending_messages), 1)

    def test_social_score_disclosure_and_relationship_updates(self) -> None:
        runtime = RuntimeLoop(load_project("configs/system_config.default.json"))
        aoi = runtime.get_npc("npc.aoi")
        runtime.slave_state.current_place_id = aoi.state.current_place_id
        score = runtime.social.interaction_score(aoi.state, runtime.slave_state, {"scene_mood": "public_busy"})
        self.assertGreaterEqual(score, 0.25)
        gate = runtime.social.disclosure_gate("npc.aoi", "slave.main", privacy_level=4)
        self.assertFalse(gate["allow"])
        runtime.social.update_relationship("npc.aoi", "slave.main", {"trust": 60, "familiarity": 60}, runtime.clock.iso())
        gate = runtime.social.disclosure_gate("npc.aoi", "slave.main", privacy_level=4)
        self.assertTrue(gate["allow"])
        before = runtime.social.relationship("npc.aoi", "slave.main")["trust"]
        runtime.social.update_relationship("npc.aoi", "slave.main", {"trust": -10, "affinity": -3}, runtime.clock.iso())
        self.assertLess(runtime.social.relationship("npc.aoi", "slave.main")["trust"], before)
        apology_before = runtime.social.relationship("npc.aoi", "slave.main")["affinity"]
        runtime.social.update_relationship("npc.aoi", "slave.main", {"affinity": 4, "trust": 2}, runtime.clock.iso())
        self.assertGreater(runtime.social.relationship("npc.aoi", "slave.main")["affinity"], apology_before)

    def test_memory_candidate_recall_and_private_filtering(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = FileMemoryStore(tmp)
            store.write_candidate(
                "npc.aoi",
                {
                    "sim_time": "2026-05-08T08:00:00+09:00",
                    "summary": "Aoi worries about student council pressure.",
                    "visibility": "private",
                    "importance": 0.8,
                    "tags": ["aoi", "student"],
                },
            )
            self.assertEqual(store.recall("npc.aoi", "student pressure", requesting_actor="slave.main"), [])
            self.assertEqual(len(store.recall("npc.aoi", "student pressure", requesting_actor="master.world")), 1)
            store.write_candidate(
                "slave.main",
                {
                    "sim_time": "2026-05-08T09:00:00+09:00",
                    "summary": "Talked about the old station ticket.",
                    "visibility": "private",
                    "importance": 0.7,
                    "tags": ["ticket", "station"],
                },
            )
            self.assertEqual(len(store.recall("slave.main", "station ticket")), 1)

    def test_memory_visibility_values_match_schema_semantics(self) -> None:
        self.assertTrue(can_read_memory("public", "npc.aoi", "slave.main"))
        self.assertTrue(can_read_memory("private", "npc.aoi", "npc.aoi"))
        self.assertFalse(can_read_memory("private", "npc.aoi", "slave.main"))
        self.assertFalse(can_read_memory("master_only", "npc.aoi", "npc.aoi"))
        self.assertTrue(can_read_memory("system", "npc.aoi", "master.world"))

    def test_memory_id_is_stable_for_same_candidate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            first = FileMemoryStore(Path(tmp) / "a").write_candidate(
                "slave.main",
                {"sim_time": "2026-05-08T09:00:00+09:00", "summary": "same", "visibility": "private"},
            )
            second = FileMemoryStore(Path(tmp) / "b").write_candidate(
                "slave.main",
                {"sim_time": "2026-05-08T09:00:00+09:00", "summary": "same", "visibility": "private"},
            )
            self.assertEqual(first["memory_id"], second["memory_id"])


if __name__ == "__main__":
    unittest.main()
