from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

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


if __name__ == "__main__":
    unittest.main()
