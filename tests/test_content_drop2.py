from __future__ import annotations

import dataclasses
import json
import tempfile
import unittest
from pathlib import Path

from agent_world.config.loader import load_project, validate_project
from agent_world.memory.file_memory import FileMemoryStore
from agent_world.runtime.loop import RuntimeLoop
from agent_world.runtime.scheduler import (
    DayContext,
    EventScheduler,
    deterministic_weather,
    probability_roll,
)
from agent_world.tasks.registry import TaskRegistry
from agent_world.world.secrets import SecretLedger


def _context(**overrides):
    base = {
        "day_key": "2026-05-12",
        "weather": "clear",
        "visited_places": frozenset({"place.arcade", "place.seawall"}),
        "relationship_min_ok": lambda mins: True,
    }
    base.update(overrides)
    return DayContext(**base)


class SchedulerTriggerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.project = load_project()
        self.templates = self.project.events["event_templates"]
        self.by_id = {template["event_id"]: template for template in self.templates}

    def test_scheduler_honors_date_windows(self) -> None:
        scheduler = EventScheduler([self.by_id["event.town_app_lighthouse_shadow"]], seed=42)
        self.assertFalse(scheduler.conditions_met(self.by_id["event.town_app_lighthouse_shadow"], _context(day_key="2026-05-08")))
        self.assertTrue(scheduler.conditions_met(self.by_id["event.town_app_lighthouse_shadow"], _context(day_key="2026-05-09")))
        meeting = self.by_id["event.lighthouse_meeting"]
        self.assertTrue(scheduler.conditions_met(meeting, _context(day_key="2026-05-10")))
        self.assertFalse(scheduler.conditions_met(meeting, _context(day_key="2026-05-11")))

    def test_scheduler_probability_is_deterministic_and_day_sensitive(self) -> None:
        first = probability_roll(42, "2026-05-12", "event.microgrid_glitch")
        self.assertEqual(first, probability_roll(42, "2026-05-12", "event.microgrid_glitch"))
        self.assertNotEqual(first, probability_roll(43, "2026-05-12", "event.microgrid_glitch"))
        rolls = {probability_roll(42, day, "event.microgrid_glitch") for day in ("2026-05-12", "2026-05-13", "2026-05-14")}
        self.assertGreater(len(rolls), 1)
        for value in rolls:
            self.assertGreaterEqual(value, 0.0)
            self.assertLess(value, 1.0)

    def test_scheduler_honors_weather(self) -> None:
        scheduler = EventScheduler([self.by_id["event.library_rain_leak"]], seed=42)
        template = self.by_id["event.library_rain_leak"]
        self.assertTrue(scheduler.conditions_met(template, _context(weather="rain")))
        self.assertFalse(scheduler.conditions_met(template, _context(weather="clear")))

    def test_scheduler_honors_place_visits(self) -> None:
        scheduler = EventScheduler([self.by_id["event.arcade_score_challenge"]], seed=42)
        template = self.by_id["event.arcade_score_challenge"]
        self.assertTrue(scheduler.conditions_met(template, _context(visited_places=frozenset({"place.arcade"}))))
        self.assertFalse(scheduler.conditions_met(template, _context(visited_places=frozenset({"place.library"}))))

    def test_scheduler_honors_relationship_min(self) -> None:
        scheduler = EventScheduler([self.by_id["event.rain_shelter_bond"]], seed=42)
        template = self.by_id["event.rain_shelter_bond"]
        self.assertTrue(scheduler.conditions_met(template, _context(weather="rain", relationship_min_ok=lambda mins: True)))
        self.assertFalse(scheduler.conditions_met(template, _context(weather="rain", relationship_min_ok=lambda mins: False)))

    def test_once_templates_fire_once_and_daily_templates_reroll(self) -> None:
        once = self.by_id["event.seawall_lost_item"]
        daily = self.by_id["event.arcade_score_challenge"]
        scheduler = EventScheduler([once, daily], seed=42)
        fired = scheduler.daily_roll(_context(), {"event.seawall_lost_item": 1, "event.arcade_score_challenge": 3})
        fired_ids = [template["event_id"] for template in fired]
        self.assertNotIn("event.seawall_lost_item", fired_ids)
        self.assertIn("event.arcade_score_challenge", fired_ids)

    def test_weather_is_deterministic_per_seed_and_day(self) -> None:
        self.assertEqual(deterministic_weather(42, "2026-05-12"), deterministic_weather(42, "2026-05-12"))
        values = {deterministic_weather(42, f"2026-05-{day:02d}") for day in range(8, 22)}
        self.assertTrue(values <= {"clear", "rain"})
        self.assertGreater(len(values), 1)


class EventEffectWiringTests(unittest.TestCase):
    def setUp(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.runtime = RuntimeLoop(load_project(), seed=42)
        self.runtime.memory = FileMemoryStore(Path(tempfile.mkdtemp()) / "memory")
        self.templates = {t["event_id"]: t for t in self.runtime.project.events["event_templates"]}

    def test_all_create_tasks_resolve_against_registry(self) -> None:
        registry = TaskRegistry()
        for template in self.runtime.project.events["event_templates"]:
            for name in template.get("effects", {}).get("create_tasks", []):
                self.assertIn(name, registry.tasks, f"{template['event_id']} references unknown task {name}")

    def test_spawn_item_lands_at_template_place(self) -> None:
        before = len(self.runtime.world.place_items.get("place.seawall", []))
        self.runtime._fire_event(self.templates["event.seawall_lost_item"], "2026-05-18", "clear")
        placed = self.runtime.world.place_items["place.seawall"]
        self.assertEqual(len(placed), before + 1)
        self.assertEqual(placed[-1]["item_id"], "item.old_station_ticket")
        self.assertNotIn("place.arcade", {place for place in self.runtime.world.place_items if place != "place.seawall"})

    def test_relationship_delta_applies_to_strongest_pair(self) -> None:
        self.runtime.social.update_relationship("npc.riku", "slave.main", {"familiarity": 20, "trust": 30}, "2026-05-12T08:00:00+09:00")
        self.runtime.social.update_relationship("npc.aoi", "slave.main", {"familiarity": 5, "trust": 5}, "2026-05-12T08:00:00+09:00")
        edge_before = self.runtime.social.relationship("npc.riku", "slave.main")["familiarity"]
        self.runtime._fire_event(self.templates["event.rain_shelter_bond"], "2026-05-12", "rain")
        edge_after = self.runtime.social.relationship("npc.riku", "slave.main")["familiarity"]
        self.assertEqual(edge_after, edge_before + 5)
        delta_events = [e for e in self.runtime.event_bus.events if e["type"] == "relationship.event_delta"]
        self.assertEqual(len(delta_events), 1)
        self.assertEqual(delta_events[0]["from"], "npc.riku")

    def test_master_alert_emits_audited_event(self) -> None:
        self.runtime._fire_event(self.templates["event.microgrid_glitch"], "2026-05-10", "clear")
        alerts = [e for e in self.runtime.event_bus.events if e["type"] == "alert.master"]
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0]["actor_id"], "master.world")
        self.assertEqual(self.runtime.metrics["master_alerts"], 1)
        self.assertIn("flag.archive_gate_hint", self.runtime.flags)

    def test_conflict_state_transitions(self) -> None:
        self.assertEqual(self.runtime.conflicts["conflict.lighthouse_demolition"]["state"], "latent")
        self.runtime._fire_event(self.templates["event.lighthouse_meeting"], "2026-05-10", "clear")
        self.assertEqual(self.runtime.conflicts["conflict.lighthouse_demolition"]["state"], "triggered")
        changes = [e for e in self.runtime.event_bus.events if e["type"] == "conflict.state_changed"]
        self.assertEqual(len(changes), 1)
        self.assertEqual(changes[0]["to"], "triggered")
        spread = [e for e in self.runtime.event_bus.events if e["type"] == "rumor.spread" and e["rumor_id"] == "rumor.lighthouse_meeting_arguments"]
        self.assertGreaterEqual(len(spread), 1)

    def test_reveal_place_sets_required_unlock_flags(self) -> None:
        self.runtime._fire_event(self.templates["event.lighthouse_meeting"], "2026-05-10", "clear")
        self.assertTrue(self.runtime.flags.get("flag.old_lighthouse_visible"))
        self.assertIn("place.old_lighthouse", self.runtime.metrics["hidden_unlocks"])

    def test_lighthouse_meeting_fires_on_its_fixed_date_in_full_run(self) -> None:
        summary = self.runtime.run_days(3)
        self.assertGreaterEqual(summary["days_run"], 3)
        self.assertIn("place.old_lighthouse", summary["hidden_unlocks"])
        triggered = [e for e in self.runtime.event_bus.events if e["type"] == "event.triggered" and e["event_id"] == "event.lighthouse_meeting"]
        self.assertEqual(len(triggered), 1)
        self.assertEqual(triggered[0]["day_key"], "2026-05-10")

    def test_created_tasks_land_on_slave_todo_list(self) -> None:
        self.runtime._fire_event(self.templates["event.festival_volunteer_call"], "2026-05-09", "clear")
        names = [entry["task_name"] for entry in self.runtime.slave_state.todo_list]
        self.assertIn("prepare_festival_booth", names)
        self.assertIn("prepare_festival_booth", self.runtime.metrics["tasks_created"])
        self.runtime._fire_event(self.templates["event.festival_volunteer_call"], "2026-05-10", "clear")
        self.assertEqual(names.count("prepare_festival_booth"), 1)


class SecretsLedgerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.project = load_project()
        with tempfile.TemporaryDirectory() as tmp:
            self.runtime = RuntimeLoop(self.project, seed=42)
        self.runtime.memory = FileMemoryStore(Path(tempfile.mkdtemp()) / "memory")

    def test_roster_secrets_resolve_against_ledger(self) -> None:
        ledger = SecretLedger.from_config(self.project.secrets)
        roster_ids = set()
        for npc in self.project.npc_roster["npcs"]:
            roster_ids.update(npc.get("secrets") or [])
        self.assertEqual(roster_ids, set(ledger.secrets))
        self.assertEqual(len(ledger.secrets), 8)

    def test_validation_rejects_unknown_holder(self) -> None:
        broken = dataclasses.replace(
            self.project,
            secrets={"secrets": [{"secret_id": "secret.ghost.does_not_exist", "holder_ids": ["npc.unknown"], "summary": "x", "visibility": "private", "disclosure": {"trust_min": 1, "familiarity_min": 1}}]},
        )
        with self.assertRaises(Exception) as caught:
            validate_project(broken)
        self.assertIn("npc.unknown", str(caught.exception))

    def test_validation_rejects_dangling_roster_secret(self) -> None:
        roster = json.loads(json.dumps(self.project.npc_roster))
        roster["npcs"][0]["secrets"] = ["secret.not.in.ledger"]
        broken = dataclasses.replace(self.project, npc_roster=roster)
        with self.assertRaises(Exception) as caught:
            validate_project(broken)
        self.assertIn("secret.not.in.ledger", str(caught.exception))

    def test_secret_withheld_at_low_trust_and_disclosed_at_high_trust(self) -> None:
        first = self.runtime.talk("npc.aoi", "学生会的压力是不是很大？")
        records = first["result"]["secret_disclosures"]
        aoi = [record for record in records if record["secret_id"] == "secret.aoi.student_council_pressure"]
        self.assertEqual(len(aoi), 1)
        self.assertEqual(aoi[0]["mode"], "withheld")
        self.assertFalse(aoi[0].get("allow", False))
        withheld_events = [e for e in self.runtime.event_bus.events if e["type"] == "secret.withheld"]
        self.assertGreaterEqual(len(withheld_events), 1)

        for _ in range(25):
            self.runtime.social.update_relationship("npc.aoi", "slave.main", {"trust": 3, "familiarity": 3}, self.runtime.clock.iso())
        second = self.runtime.talk("npc.aoi", "如果有什么想说的，我可以听。")
        disclosed_events = [e for e in self.runtime.event_bus.events if e["type"] == "secret.disclosed"]
        self.assertGreaterEqual(len(disclosed_events), 1)
        self.assertEqual(disclosed_events[0]["secret_id"], "secret.aoi.student_council_pressure")
        self.assertEqual(self.runtime.metrics["secret_disclosures"][0]["secret_id"], "secret.aoi.student_council_pressure")
        recalled = self.runtime.memory.recall("slave.main", "student council pressure secret")
        self.assertTrue(any("secret.aoi.student_council_pressure" in node["tags"] for node in recalled))

    def test_event_flag_gated_secret_stays_withheld_until_flag_set(self) -> None:
        for _ in range(25):
            self.runtime.social.update_relationship("npc.kohaku", "slave.main", {"trust": 3, "familiarity": 3}, self.runtime.clock.iso())
        blocked = self.runtime.talk("npc.kohaku", "听说你还有一首没写完的歌？")
        kohaku = [record for record in blocked["result"]["secret_disclosures"] if record["secret_id"] == "secret.kohaku.unfinished_song"]
        self.assertEqual(len(kohaku), 1)
        self.assertEqual(kohaku[0]["mode"], "withheld")
        self.assertIn("flag.library_archive_access", kohaku[0]["reason"])

        self.runtime.flags["flag.library_archive_access"] = True
        opened = self.runtime.talk("npc.kohaku", "档案室里是不是藏着你那首歌？")
        kohaku_after = [record for record in opened["result"]["secret_disclosures"] if record["secret_id"] == "secret.kohaku.unfinished_song"]
        self.assertEqual(len(kohaku_after), 1)
        self.assertEqual(kohaku_after[0]["mode"], "full")


class FourteenDaySmokeTests(unittest.TestCase):
    def _run_fourteen_days(self, root: Path) -> dict:
        runtime = RuntimeLoop(load_project(), seed=42)
        runtime.memory = FileMemoryStore(root / "memory")
        runtime.run_days(14)
        runtime.export_state(root / "export.json")
        return runtime.snapshot()

    def test_events_keep_firing_after_day_eight(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            runtime = RuntimeLoop(load_project(), seed=42)
            runtime.memory = FileMemoryStore(root / "memory")
            summary = runtime.run_days(14)
            self.assertGreaterEqual(summary["days_run"], 14)
            triggered = [e for e in runtime.event_bus.events if e["type"] == "event.triggered"]
            late = [e for e in triggered if e["day_key"] > "2026-05-15"]
            self.assertGreaterEqual(len(late), 1, f"no events after day 8; fired={[e['day_key'] + ':' + e['event_id'] for e in triggered]}")
            self.assertEqual(len(runtime.weather_log), 14)
            self.assertIn("place.old_lighthouse", summary["hidden_unlocks"])
            self.assertIn("prepare_festival_booth", runtime.metrics["tasks_created"])
            self.assertGreaterEqual(summary["master_alert_count"], 1)
            self.assertGreaterEqual(summary["conflict_change_count"], 1)
            spread = [e for e in runtime.event_bus.events if e["type"] == "rumor.spread" and e["rumor_id"] == "rumor.lighthouse_meeting_arguments"]
            self.assertGreaterEqual(len(spread), 1)

    def test_fourteen_day_rerun_is_byte_identical(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_a, tempfile.TemporaryDirectory() as tmp_b:
            snapshot_a = self._run_fourteen_days(Path(tmp_a))
            snapshot_b = self._run_fourteen_days(Path(tmp_b))
            self.assertEqual(
                json.dumps(snapshot_a, ensure_ascii=False, sort_keys=True),
                json.dumps(snapshot_b, ensure_ascii=False, sort_keys=True),
            )


if __name__ == "__main__":
    unittest.main()
