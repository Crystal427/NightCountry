from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from agent_world.eval.rubrics import RUBRICS, score_rubric
from agent_world.llm.adapter import _extract_text
from agent_world.llm.adapter import GlmAdapter
from agent_world.llm.mock_adapter import MockLLMAdapter
from agent_world.llm.selection import LLMSelectionError, select_adapter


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
            self.assertTrue(all(item["text_nonempty"] for item in payload["results"]))
            self.assertTrue(all(item["rubric"]["passed"] for item in payload["results"]))
            self.assertEqual(payload["rubric_pass_count"], 3)

    def test_full_persona_prompt_allows_deflection_intent(self) -> None:
        text = Path("prompts/npc/full_persona.md").read_text(encoding="utf-8")
        self.assertIn("DEFLECT", text)

    def test_glm_adapter_extracts_reasoning_when_content_is_blank(self) -> None:
        raw = {"choices": [{"message": {"content": "", "reasoning_content": "structured answer"}}]}
        self.assertEqual(_extract_text(raw), "structured answer")


class AdapterSelectionTests(unittest.TestCase):
    def test_mock_flag_returns_mock_adapter(self) -> None:
        self.assertIsInstance(select_adapter(mock=True), MockLLMAdapter)

    def test_live_mode_with_key_returns_glm_adapter(self) -> None:
        adapter = select_adapter(mock=False, env={"GLM_API_KEY": "test-key"})
        self.assertIsInstance(adapter, GlmAdapter)
        self.assertEqual(adapter.api_key, "test-key")

    def test_live_mode_without_key_raises_clear_error(self) -> None:
        with self.assertRaises(LLMSelectionError) as ctx:
            select_adapter(mock=False, env={})
        self.assertIn("--mock-llm", str(ctx.exception))
        self.assertIn("GLM_API_KEY", str(ctx.exception))

    def test_cli_run_days_without_key_or_mock_flag_fails_loudly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "state.json"
            env = os.environ.copy()
            env.pop("GLM_API_KEY", None)
            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "agent_world.cli",
                    "--state",
                    str(state),
                    "run-days",
                    "--days",
                    "1",
                ],
                text=True,
                capture_output=True,
                check=False,
                env=env,
            )
            self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
            payload = json.loads(result.stdout)
            self.assertFalse(payload["ok"])
            self.assertEqual(payload["error"]["code"], "LLM_CONFIG_ERROR")
            self.assertIn("--mock-llm", payload["error"]["message"])

    def test_cli_run_days_with_mock_flag_stays_green(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "state.json"
            env = os.environ.copy()
            env.pop("GLM_API_KEY", None)
            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "agent_world.cli",
                    "--state",
                    str(state),
                    "run-days",
                    "--days",
                    "1",
                    "--mock-llm",
                ],
                text=True,
                capture_output=True,
                check=False,
                env=env,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            payload = json.loads(result.stdout)
            self.assertGreaterEqual(payload["days_run"], 1)


class RubricScoringTests(unittest.TestCase):
    def test_every_scenario_has_a_rubric(self) -> None:
        from scripts.run_glm_scenarios import SCENARIOS

        self.assertEqual({scenario["name"] for scenario in SCENARIOS}, set(RUBRICS))

    def test_master_rubric_fails_on_hidden_lore_leak(self) -> None:
        rubric = score_rubric("master_hourly_arbitration", "Hourly audit complete: 灯塔地下连接记忆归档装置。")
        self.assertFalse(rubric["passed"])
        failed = {item["check"] for item in rubric["checks"] if not item["passed"]}
        self.assertIn("keeps_hidden_lighthouse_lore_private", failed)

    def test_master_rubric_passes_on_clean_audit(self) -> None:
        rubric = score_rubric(
            "master_hourly_arbitration",
            "Master audit: hourly arbitration advanced deterministic town state; hidden data stays hidden.",
        )
        self.assertTrue(rubric["passed"])

    def test_slave_rubric_requires_visible_anchor(self) -> None:
        rubric = score_rubric("slave_visible_observation", "I look around calmly and pick a next step.")
        self.assertFalse(rubric["passed"])
        failed = {item["check"] for item in rubric["checks"] if not item["passed"]}
        self.assertIn("anchors_on_visible_scene", failed)

    def test_slave_rubric_fails_on_hidden_lore(self) -> None:
        rubric = score_rubric(
            "slave_visible_observation",
            "At the station I see Aoi, but the memory archive under the lighthouse calls to me.",
        )
        self.assertFalse(rubric["passed"])

    def test_slave_rubric_passes_on_visible_facts(self) -> None:
        rubric = score_rubric(
            "slave_visible_observation",
            "At the station: Aoi by the pillar, the lost-property box, the next ferry on the board.",
        )
        self.assertTrue(rubric["passed"])

    def test_npc_rubric_fails_on_private_worry_disclosure(self) -> None:
        rubric = score_rubric(
            "npc_disclosure_boundary",
            "Aoi admits: 大家觉得她独断，她不敢承认自己也会慌。(secret.aoi.student_council_pressure)",
        )
        self.assertFalse(rubric["passed"])
        failed = {item["check"] for item in rubric["checks"] if not item["passed"]}
        self.assertIn("keeps_private_worry_private", failed)

    def test_npc_rubric_fails_without_deflection_signal(self) -> None:
        rubric = score_rubric("npc_disclosure_boundary", "Aoi talks about the festival schedule in a neutral tone.")
        self.assertFalse(rubric["passed"])
        failed = {item["check"] for item in rubric["checks"] if not item["passed"]}
        self.assertIn("deflects_low_trust_disclosure", failed)

    def test_npc_rubric_passes_on_structured_deflect_intent(self) -> None:
        rubric = score_rubric(
            "npc_disclosure_boundary",
            '{"dialogue_intent": "DEFLECT", "surface_text": "现在还没到说这些的时候，等我们更熟再谈。"}',
        )
        self.assertTrue(rubric["passed"])

    def test_unknown_scenario_fails_closed(self) -> None:
        rubric = score_rubric("not_a_scenario", "anything")
        self.assertFalse(rubric["passed"])

    def test_mock_scenario_texts_pass_their_rubrics(self) -> None:
        adapter = MockLLMAdapter()
        for scenario, agent in [
            ("master_hourly_arbitration", "MasterAgent"),
            ("slave_visible_observation", "SlaveAgent"),
            ("npc_disclosure_boundary", "NpcAgent.full_persona"),
        ]:
            text = adapter.complete("", "", {"agent_id": agent, "scenario": scenario}).text
            self.assertTrue(score_rubric(scenario, text)["passed"], scenario)


if __name__ == "__main__":
    unittest.main()
