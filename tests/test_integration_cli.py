from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from agent_world.agents.base import Action
from agent_world.runtime.loop import RuntimeLoop


class IntegrationCliTests(unittest.TestCase):
    def test_three_day_run_meets_observable_mvp_thresholds(self) -> None:
        runtime = RuntimeLoop.from_config(seed=42)
        summary = runtime.run_days(3)
        self.assertGreaterEqual(summary["days_run"], 3)
        self.assertGreaterEqual(summary["npc_moved_count"], 10)
        self.assertGreaterEqual(summary["social_interaction_count"], 5)
        self.assertGreaterEqual(summary["relationship_change_count"], 3)
        self.assertGreaterEqual(summary["event_trigger_count"], 1)
        self.assertGreaterEqual(summary["rumor_max_known_by"], 3)
        self.assertIn("place.old_lighthouse", summary["hidden_unlocks"])

    def test_cli_e2e_script_exports_expected_sections(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "state.json"
            out = Path(tmp) / "snapshot.json"
            base = [sys.executable, "-m", "agent_world.cli", "--state", str(state)]
            commands = [
                base + ["validate", "--config", "configs/system_config.default.json"],
                base + ["start", "--config", "configs/system_config.default.json", "--mock-llm"],
                base + ["observe", "--actor", "slave.main"],
                base + ["move", "--actor", "slave.main", "--to", "place.station"],
                base + ["talk", "--actor", "slave.main", "--to", "npc.riku", "--message", "你在拍什么？"],
                base + ["move", "--actor", "slave.main", "--to", "place.cafe"],
                base + ["use", "--actor", "slave.main", "--object", "obj.cafe.notice_board"],
                base + ["run-days", "--days", "3", "--mock-llm", "--seed", "42"],
                base + ["export-state", "--out", str(out)],
            ]
            for command in commands:
                result = subprocess.run(command, text=True, capture_output=True, check=False)
                self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
                self.assertIn("{", result.stdout)
            exported = json.loads(out.read_text(encoding="utf-8"))
            for key in ["memory", "relationships", "events", "inventory"]:
                self.assertIn(key, exported)
            self.assertGreaterEqual(exported["summary"]["event_trigger_count"], 1)

    def test_cli_rejects_unsupported_actor_instead_of_silent_slave_mutation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "state.json"
            start = subprocess.run(
                [sys.executable, "-m", "agent_world.cli", "--state", str(state), "start", "--mock-llm"],
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertEqual(start.returncode, 0, start.stdout + start.stderr)
            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "agent_world.cli",
                    "--state",
                    str(state),
                    "move",
                    "--actor",
                    "npc.aoi",
                    "--to",
                    "place.station",
                ],
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertNotEqual(result.returncode, 0)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["error"]["code"], "RUNTIME_ERROR")
            self.assertIn("Unsupported actor", payload["error"]["message"])

    def test_snapshot_restore_roundtrips_agent_fields(self) -> None:
        runtime = RuntimeLoop.from_config(seed=42)
        runtime.slave_state.current_action = Action("act.wait", "slave.main", "wait", "Wait", interruptibility="soft_locked")
        runtime.slave_state.pending_messages.append({"from": "user", "message": "later"})
        runtime.get_npc("npc.aoi").state.mood = "Sad"
        runtime.use_object("obj.player_room.backpack_hook")
        snapshot = runtime.snapshot()
        restored = RuntimeLoop.from_config(seed=42)
        restored.apply_snapshot(snapshot)
        self.assertEqual(restored.slave_state.current_action.type, "wait")
        self.assertEqual(restored.slave_state.pending_messages[0]["message"], "later")
        self.assertEqual(restored.get_npc("npc.aoi").state.mood, "Sad")
        self.assertIn("obj.player_room.backpack_hook", restored.world.object_history)

    def test_live_glm_harness_without_key_fails_as_real_gate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "live_missing_key.json"
            env = os.environ.copy()
            env.pop("GLM_API_KEY", None)
            result = subprocess.run(
                [
                    sys.executable,
                    "scripts/run_glm_scenarios.py",
                    "--live",
                    "--output",
                    str(output),
                    "--base-url",
                    "https://open.bigmodel.cn/api/coding/paas/v4",
                    "--model",
                    "glm-5.1",
                ],
                text=True,
                capture_output=True,
                check=False,
                env=env,
            )
            self.assertEqual(result.returncode, 3, result.stdout + result.stderr)
            payload = json.loads(output.read_text(encoding="utf-8"))
            self.assertFalse(payload["ok"])
            self.assertTrue(all(not item["used_fallback"] for item in payload["results"]))


if __name__ == "__main__":
    unittest.main()
