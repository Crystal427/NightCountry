from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class GlmScenarioTests(unittest.TestCase):
    def test_three_agent_scenario_harness_runs_with_mock_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "glm_scenarios.json"
            result = subprocess.run(
                [
                    sys.executable,
                    "scripts/run_glm_scenarios.py",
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
            )
            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
            payload = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(payload["scenario_count"], 3)
            self.assertEqual({item["agent"] for item in payload["results"]}, {"MasterAgent", "SlaveAgent", "NpcAgent.full_persona"})
            self.assertTrue(all(item["model"] == "glm-5.1" for item in payload["results"]))
            self.assertTrue(all(item["base_url"] == "https://open.bigmodel.cn/api/coding/paas/v4" for item in payload["results"]))


if __name__ == "__main__":
    unittest.main()
