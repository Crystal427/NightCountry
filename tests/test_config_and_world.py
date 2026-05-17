from __future__ import annotations

import unittest

from agent_world.agents.base import AgentState
from agent_world.config.loader import ConfigValidationError, load_project
from agent_world.config.validator import raise_if_issues, validate_json_schema
from agent_world.runtime.loop import RuntimeLoop
from agent_world.world.ascii_space import AsciiSpace


class ConfigAndWorldTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.project = load_project("configs/system_config.default.json")

    def test_default_configs_load_and_validate(self) -> None:
        self.assertEqual(self.project.world["world_id"], "world.starlantern_town")
        self.assertEqual(len(self.project.npc_roster["npcs"]), 24)

    def test_missing_required_field_raises_config_schema_invalid(self) -> None:
        schema = self.project.schemas["npc.schema.json"]
        invalid = {"id": "npc.bad"}
        with self.assertRaises(ConfigValidationError) as raised:
            raise_if_issues(validate_json_schema(invalid, schema))
        self.assertEqual(raised.exception.code, "CONFIG_SCHEMA_INVALID")

    def test_ascii_map_width_coordinate_and_actor_priority(self) -> None:
        rows = self.project.world["ascii_map"]["rows"]
        self.assertEqual(len({len(row) for row in rows}), 1)
        space = AsciiSpace(rows)
        coord = space.parse_coordinate("G04")
        rendered = space.render({(coord.row, coord.col): "n", (coord.row, coord.col): "@"})
        self.assertEqual(rendered.splitlines()[coord.row][coord.col], "@")

    def test_hidden_place_is_filtered_from_slave_render(self) -> None:
        runtime = RuntimeLoop(self.project)
        rendered = runtime.world.render(runtime.slave_state, runtime.npcs, runtime.flags)
        hidden = runtime.world.place_coordinate("place.old_lighthouse")
        assert hidden is not None
        self.assertNotEqual(rendered.splitlines()[hidden.row][hidden.col], "?")

    def test_move_hidden_place_fails_visibility(self) -> None:
        runtime = RuntimeLoop(self.project)
        result = runtime.move("place.old_lighthouse")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"]["code"], "BLOCKED_BY_VISIBILITY")

    def test_move_take_and_use_update_state(self) -> None:
        runtime = RuntimeLoop(self.project)
        self.assertTrue(runtime.move("place.station")["ok"])
        take = runtime.take("item.old_station_ticket")
        self.assertTrue(take["ok"])
        self.assertTrue(any(item["item_id"] == "item.old_station_ticket" for item in runtime.slave_state.inventory))
        runtime.move("place.cafe")
        used = runtime.use_object("obj.cafe.notice_board")
        self.assertTrue(used["ok"])
        self.assertIn("obj.cafe.notice_board", runtime.world.object_history)


if __name__ == "__main__":
    unittest.main()
