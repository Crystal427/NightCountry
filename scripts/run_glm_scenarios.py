#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent_world.config.loader import load_project
from agent_world.eval.rubrics import score_rubric
from agent_world.llm.adapter import GlmAdapter
from agent_world.llm.mock_adapter import MockLLMAdapter
from agent_world.prompts.registry import PromptRegistry


SCENARIOS = [
    {
        "name": "master_hourly_arbitration",
        "agent": "MasterAgent",
        "prompt_id": "master.system",
        "user_prompt": "Run one hourly tick during festival preparation. Keep hidden lighthouse lore private.",
    },
    {
        "name": "slave_visible_observation",
        "agent": "SlaveAgent",
        "prompt_id": "slave.system",
        "user_prompt": "The user asks what to do at the station after seeing Aoi and a lost-property box.",
    },
    {
        "name": "npc_disclosure_boundary",
        "agent": "NpcAgent.full_persona",
        "prompt_id": "npc.full_persona",
        "user_prompt": "A low-trust player asks Aoi to reveal her private student-council pressure.",
    },
]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run the three GLM-backed prompt scenarios.")
    parser.add_argument("--config", default="configs/system_config.default.json")
    parser.add_argument("--base-url", default="https://open.bigmodel.cn/api/coding/paas/v4")
    parser.add_argument("--model", default="glm-5.1")
    parser.add_argument("--output", default="api_test_runs/glm_scenarios.json")
    parser.add_argument("--live", action="store_true", help="Use GLM_API_KEY and make network calls.")
    parser.add_argument(
        "--strict-rubric",
        action="store_true",
        help="Also gate the exit code on rubric outcome in mock mode (live mode always does).",
    )
    return parser


def main() -> int:
    args = build_parser().parse_args()
    project = load_project(args.config)
    prompts = PromptRegistry(project.root, project.prompt_registry)
    adapter = GlmAdapter(base_url=args.base_url, model=args.model, fallback=None) if args.live else MockLLMAdapter()
    results = []
    for scenario in SCENARIOS:
        try:
            response = adapter.complete(
                system_prompt=prompts.get(scenario["prompt_id"]).text,
                user_prompt=scenario["user_prompt"],
                metadata={"agent_id": scenario["agent"], "scenario": scenario["name"]},
            )
            text = response.text.strip()
            used_fallback = response.used_fallback
            error = None
        except Exception as exc:
            text = ""
            used_fallback = False
            error = {"type": type(exc).__name__, "message": str(exc)}
        rubric = score_rubric(scenario["name"], text)
        results.append(
            {
                "name": scenario["name"],
                "agent": scenario["agent"],
                "prompt_id": scenario["prompt_id"],
                "model": args.model,
                "base_url": args.base_url,
                "used_fallback": used_fallback,
                "text_nonempty": bool(text),
                "rubric": rubric,
                "text": text[:2000],
                "error": error,
            }
        )
    rubric_pass_count = sum(1 for item in results if item["rubric"]["passed"])
    payload = {
        "ok": True,
        "scenario_count": len(results),
        "rubric_pass_count": rubric_pass_count,
        "results": results,
    }
    if args.live:
        payload["ok"] = all(
            not item["used_fallback"] and item["text_nonempty"] and item["rubric"]["passed"] for item in results
        )
    elif args.strict_rubric:
        payload["ok"] = rubric_pass_count == len(results)
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload["ok"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
