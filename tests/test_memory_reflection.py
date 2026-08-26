from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from agent_world.memory.file_memory import FileMemoryStore
from agent_world.runtime.loop import RuntimeLoop


def write_sample_candidates(store: FileMemoryStore, actor_id: str = "npc.aoi") -> list[dict]:
    first = store.write_candidate(
        actor_id,
        {
            "sim_time": "2026-05-08T10:00:00+09:00",
            "summary": "Sketches the seawall lighthouse silhouette before class.",
            "visibility": "private",
            "importance": 0.8,
            "tags": ["lighthouse"],
        },
    )
    second = store.write_candidate(
        actor_id,
        {
            "sim_time": "2026-05-08T15:30:00+09:00",
            "summary": "Hears a rumor about the old lighthouse keeper.",
            "visibility": "private",
            "importance": 0.6,
            "tags": ["lighthouse", "rumor"],
        },
    )
    return [first, second]


class MemoryReflectionTests(unittest.TestCase):
    def test_reflect_is_deterministic_and_input_driven(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_a, tempfile.TemporaryDirectory() as tmp_b:
            store_a = FileMemoryStore(Path(tmp_a) / "run1")
            store_b = FileMemoryStore(Path(tmp_b) / "run2")
            write_sample_candidates(store_a)
            write_sample_candidates(store_b)
            first = store_a.reflect("npc.aoi", "2026-05-09T00:00:00+09:00")
            second = store_b.reflect("npc.aoi", "2026-05-09T00:00:00+09:00")
            self.assertEqual(first, second)
            self.assertEqual(
                (Path(tmp_a) / "run1" / "agents" / "npc.aoi" / "reflections.md").read_text(encoding="utf-8"),
                (Path(tmp_b) / "run2" / "agents" / "npc.aoi" / "reflections.md").read_text(encoding="utf-8"),
            )
            self.assertNotIn("Recent interactions should be carried", first["insight"])
            self.assertIn("lighthouse", first["insight"])
            self.assertIn("Reviewed 2 memories", first["insight"])
            self.assertEqual(first["importance"], 0.75)
            self.assertEqual(first["topics"], ["lighthouse", "rumor"])
            self.assertEqual(first["source_count"], 2)

    def test_reflect_changes_with_different_inputs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = FileMemoryStore(tmp)
            nodes = write_sample_candidates(store)
            baseline = store.reflect("npc.aoi", "2026-05-09T00:00:00+09:00")
            self.assertEqual(baseline["evidence_memory_ids"], [node["memory_id"] for node in nodes])
            store.write_candidate(
                "npc.aoi",
                {
                    "sim_time": "2026-05-08T18:00:00+09:00",
                    "summary": "Council duty runs late again.",
                    "visibility": "private",
                    "importance": 0.9,
                    "tags": ["council"],
                },
            )
            richer = store.reflect("npc.aoi", "2026-05-09T00:00:00+09:00")
            self.assertNotEqual(richer["reflection_id"], baseline["reflection_id"])
            self.assertEqual(richer["source_count"], 3)
            self.assertIn("council", richer["insight"])

    def test_insight_is_recallable_and_honors_visibility(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = FileMemoryStore(tmp)
            write_sample_candidates(store)
            store.reflect("npc.aoi", "2026-05-09T00:00:00+09:00")
            own = store.recall("npc.aoi", "lighthouse reflection", requesting_actor="npc.aoi")
            self.assertTrue(any(node["type"] == "insight" for node in own))
            self.assertEqual(store.recall("npc.aoi", "lighthouse reflection", requesting_actor="slave.main"), [])
            master = store.recall("npc.aoi", "lighthouse reflection", requesting_actor="master.world")
            self.assertTrue(any(node["type"] == "insight" for node in master))
            store.reflect("npc.aoi", "2026-05-10T00:00:00+09:00", visibility="public")
            other = store.recall("npc.aoi", "lighthouse reflection", requesting_actor="slave.main")
            self.assertTrue(any(node["type"] == "insight" and node["visibility"] == "public" for node in other))

    def test_reflect_is_idempotent_for_same_day_and_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = FileMemoryStore(tmp)
            write_sample_candidates(store)
            first = store.reflect("npc.aoi", "2026-05-09T00:00:00+09:00")
            second = store.reflect("npc.aoi", "2026-05-09T00:00:00+09:00")
            self.assertEqual(first["reflection_id"], second["reflection_id"])
            graph = Path(tmp) / "graph" / "nodes.jsonl"
            nodes = [json.loads(line) for line in graph.read_text(encoding="utf-8").splitlines() if line.strip()]
            self.assertEqual(len([node for node in nodes if node["type"] == "insight"]), 1)
            reflections = (Path(tmp) / "agents" / "npc.aoi" / "reflections.md").read_text(encoding="utf-8")
            self.assertEqual(len(reflections.splitlines()), 1)

    def test_empty_memory_reflects_quiet_day(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = FileMemoryStore(tmp)
            result = store.reflect("npc.riku", "2026-05-09T00:00:00+09:00")
            self.assertEqual(result["importance"], 0.2)
            self.assertIn("No committed memories", result["insight"])
            self.assertEqual(result["evidence_memory_ids"], [])
            graph = Path(tmp) / "graph" / "nodes.jsonl"
            nodes = [json.loads(line) for line in graph.read_text(encoding="utf-8").splitlines() if line.strip()]
            self.assertEqual(len(nodes), 1)
            self.assertEqual(nodes[0]["type"], "insight")

    def test_reflection_ignores_stale_evidence_outside_window(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = FileMemoryStore(tmp)
            write_sample_candidates(store)
            stale = store.reflect("npc.aoi", "2026-05-20T00:00:00+09:00")
            self.assertEqual(stale["source_count"], 0)
            self.assertIn("No committed memories", stale["insight"])

    def test_runtime_day_end_records_reflection_artifacts(self) -> None:
        runtime = RuntimeLoop.from_config(seed=42)
        with tempfile.TemporaryDirectory() as tmp:
            runtime.memory = FileMemoryStore(tmp)
            summary = runtime.run_days(3)
            self.assertGreaterEqual(summary["days_run"], 3)
            for actor_id in ["slave.main", "npc.aoi", "npc.riku"]:
                reflections = Path(tmp) / "agents" / actor_id / "reflections.md"
                self.assertTrue(reflections.exists(), actor_id)
                self.assertEqual(len(reflections.read_text(encoding="utf-8").splitlines()), 3)
            graph = Path(tmp) / "graph" / "nodes.jsonl"
            nodes = [json.loads(line) for line in graph.read_text(encoding="utf-8").splitlines() if line.strip()]
            insights = [node for node in nodes if node["type"] == "insight"]
            self.assertEqual(len(insights), 27)
            evidenced = [node for node in insights if node.get("source_count", 0) > 0]
            self.assertTrue(evidenced)
            owner = evidenced[0]["owner_id"]
            recalled = runtime.memory.recall(owner, "social town", requesting_actor=owner)
            self.assertTrue(any(node["type"] == "insight" for node in recalled))


if __name__ == "__main__":
    unittest.main()
