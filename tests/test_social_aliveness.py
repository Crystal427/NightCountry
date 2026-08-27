from __future__ import annotations

import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from agent_world.config.loader import load_project
from agent_world.memory.file_memory import FileMemoryStore
from agent_world.runtime.loop import RuntimeLoop
from agent_world.runtime.slave_schedule import (
    SLAVE_HOME_PLACE_ID,
    SLAVE_TALKS_PER_DAY,
    AMBIENT_INTERACTIONS_PER_DAY,
    scheduled_place,
    slot_for_hour,
    talk_roll,
)


class SlaveScheduleFunctionTests(unittest.TestCase):
    def test_home_outside_outing_hours(self) -> None:
        for hour in (0, 6, 7, 8, 19, 20, 23):
            self.assertEqual(slot_for_hour(hour), None)
            self.assertEqual(scheduled_place(42, "2026-05-08", hour), SLAVE_HOME_PLACE_ID)

    def test_scheduled_place_deterministic_and_varies(self) -> None:
        days = [f"2026-05-{day:02d}" for day in range(8, 28)]
        picks = {scheduled_place(42, day, 15) for day in days}
        self.assertGreater(len(picks), 1)
        for day in days:
            self.assertEqual(scheduled_place(42, day, 15), scheduled_place(42, day, 15))
        self.assertTrue(any(scheduled_place(42, day, 15) != scheduled_place(43, day, 15) for day in days))

    def test_talk_roll_deterministic_and_varies(self) -> None:
        self.assertEqual(talk_roll(42, "2026-05-08", 10, "npc.tsumugi"), talk_roll(42, "2026-05-08", 10, "npc.tsumugi"))
        rolls = [talk_roll(42, "2026-05-08", hour, "npc.tsumugi") for hour in range(9, 19)]
        rolls += [talk_roll(42, "2026-05-08", 10, npc) for npc in ("npc.aoi", "npc.riku", "npc.mei")]
        self.assertTrue(any(rolls) and not all(rolls))


class _RuntimeTestCase(unittest.TestCase):
    def make_runtime(self, root: Path) -> RuntimeLoop:
        runtime = RuntimeLoop(load_project(), seed=42)
        runtime.memory = FileMemoryStore(root / "memory")
        return runtime


class PerDayInteractionBudgetTests(_RuntimeTestCase):
    def test_ambient_interactions_cap_per_day_and_continue_past_day_one(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            runtime = self.make_runtime(Path(tmp))
            runtime.run_days(3)
            ambient = [e for e in runtime.social.interactions if e["type"] == "social.interaction"]
            per_day = Counter(e["sim_time"][:10] for e in ambient)
            self.assertGreater(len(ambient), AMBIENT_INTERACTIONS_PER_DAY, "lifetime cap still in effect")
            for day, count in per_day.items():
                self.assertLessEqual(count, AMBIENT_INTERACTIONS_PER_DAY, f"{day} exceeded the daily budget")
            self.assertGreaterEqual(len(per_day), 3, "interactions did not continue past day 1")


class SlaveAutonomyTests(_RuntimeTestCase):
    def test_slave_leaves_home_and_returns_at_night(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            runtime = self.make_runtime(Path(tmp))
            runtime.run_days(2)
            moves = [e for e in runtime.event_bus.events if e["type"] == "slave.moved"]
            self.assertGreater(len(moves), 0)
            visited = {e["to"] for e in moves}
            self.assertIn("place.cafe", visited)
            # run_days stops at 07:00 the next morning: the slave must be home.
            self.assertEqual(runtime.slave_state.current_place_id, SLAVE_HOME_PLACE_ID)
            self.assertGreater(runtime.summary()["slave_place_visit_count"], 0)

    def test_autonomous_talks_respect_daily_cap_and_share_manual_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            runtime = self.make_runtime(Path(tmp))
            runtime.run_days(3)
            talks = [e for e in runtime.event_bus.events if e["type"] == "social.autonomous_talk"]
            self.assertGreater(len(talks), 0)
            per_day = Counter(e["sim_time"][:10] for e in talks)
            for day, count in per_day.items():
                self.assertLessEqual(count, SLAVE_TALKS_PER_DAY)
            dialogues = [i for i in runtime.social.interactions if i.get("autonomous")]
            self.assertEqual(len(dialogues), len(talks))
            for dialogue in dialogues:
                self.assertIn("secret_disclosures", dialogue)
                self.assertEqual(dialogue["actor_id"], "slave.main")

    def test_autonomous_talk_grants_same_deltas_as_manual_talk(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            manual = self.make_runtime(Path(tmp) / "a")
            before = dict(manual.social.relationship("npc.tsumugi", "slave.main"))
            manual.talk("npc.tsumugi", "你好")
            manual_delta = {
                key: manual.social.relationship("npc.tsumugi", "slave.main")[key] - before[key]
                for key in ("trust", "familiarity", "affinity")
            }
            autonomous = self.make_runtime(Path(tmp) / "b")
            before_auto = dict(autonomous.social.relationship("npc.tsumugi", "slave.main"))
            autonomous._talk_interaction(autonomous.get_npc("npc.tsumugi"), "你好", autonomous=True)
            autonomous_delta = {
                key: autonomous.social.relationship("npc.tsumugi", "slave.main")[key] - before_auto[key]
                for key in ("trust", "familiarity", "affinity")
            }
            self.assertEqual(manual_delta, autonomous_delta)
            self.assertEqual(manual_delta, {"trust": 1, "familiarity": 3, "affinity": 2})

    def test_withheld_events_occur_without_manual_talk(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            runtime = self.make_runtime(Path(tmp))
            runtime.run_days(14)
            withheld = [e for e in runtime.event_bus.events if e["type"] == "secret.withheld"]
            self.assertGreaterEqual(len(withheld), 1, "ledger never consulted during run-days")
            talk_days = {e["sim_time"][:10] for e in runtime.event_bus.events if e["type"] == "social.autonomous_talk"}
            withhold_days = {e["sim_time"][:10] for e in withheld}
            self.assertTrue(withhold_days <= talk_days)


class GateAndReflectionAcceptanceTests(_RuntimeTestCase):
    def test_rain_shelter_gap_closes_and_evidence_ratio_rises(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            runtime = self.make_runtime(Path(tmp))
            runtime.run_days(14)
            fired = [e for e in runtime.event_bus.events if e.get("event_id") == "event.rain_shelter_bond"]
            gap = self._best_slave_edge_gap(runtime)
            self.assertTrue(
                fired or gap <= 9,
                f"rain_shelter_bond did not fire and best gap is {gap}",
            )
            evidenced, total = self._reflection_evidence(runtime)
            self.assertGreater(total, 0)
            self.assertGreater(evidenced / total, 0.16, "evidenced reflection ratio did not rise above the v0.1.0 baseline")

    def test_thirty_day_run_fires_rain_shelter_bond_and_stays_deterministic(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_a, tempfile.TemporaryDirectory() as tmp_b:
            runtime_a = self.make_runtime(Path(tmp_a))
            runtime_a.run_days(30)
            snapshot_a = runtime_a.snapshot()
            fired = [e for e in runtime_a.event_bus.events if e.get("event_id") == "event.rain_shelter_bond"]
            self.assertGreaterEqual(len(fired), 1, "relationship gate never opened in 30 days")
            edges_changed_days = {c["sim_time"][:10] for c in runtime_a.social.relationship_changes}
            self.assertGreaterEqual(len(edges_changed_days), 10, "relationship state is still a day-1 photograph")

            runtime_b = self.make_runtime(Path(tmp_b))
            runtime_b.run_days(30)
            self.assertEqual(
                json.dumps(snapshot_a, ensure_ascii=False, sort_keys=True),
                json.dumps(runtime_b.snapshot(), ensure_ascii=False, sort_keys=True),
            )

    def test_snapshot_roundtrip_preserves_day_counters(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            first = self.make_runtime(root / "a")
            first.run_days(15)
            second = self.make_runtime(root / "b")
            second.apply_snapshot(first.snapshot())
            second.run_days(15)
            reference = self.make_runtime(root / "c")
            reference.run_days(30)
            self.assertEqual(second.summary(), reference.summary())
            self.assertEqual(
                json.dumps(second.snapshot(), ensure_ascii=False, sort_keys=True),
                json.dumps(reference.snapshot(), ensure_ascii=False, sort_keys=True),
            )

    def _best_slave_edge_gap(self, runtime: RuntimeLoop) -> int:
        best: int | None = None
        for (from_actor, to_actor), edge in runtime.social.edges.items():
            if "slave.main" not in (from_actor, to_actor):
                continue
            gap = max(0, 25 - int(edge.get("familiarity", 0))) + max(0, 20 - int(edge.get("trust", 0)))
            best = gap if best is None else min(best, gap)
        return best if best is not None else 999

    def _reflection_evidence(self, runtime: RuntimeLoop) -> tuple[int, int]:
        evidenced = 0
        total = 0
        agents = ["slave.main"] + [npc.state.agent_id for npc in runtime.npcs[:8]]
        for agent in agents:
            path = runtime.memory.root / "agents" / agent / "reflections.md"
            if not path.exists():
                continue
            for line in path.read_text(encoding="utf-8").splitlines():
                if "evidence=" not in line:
                    continue
                total += 1
                if "evidence=0" not in line:
                    evidenced += 1
        return evidenced, total


if __name__ == "__main__":
    unittest.main()
