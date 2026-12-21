"""Tests for the pinned JuPedSim 2.0.0 process; run inside .venv_jupedsim2."""
from __future__ import annotations

import random
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Backend" / "tools"))
import jupedsim as jps  # noqa: E402
if tuple(sys.version_info[:3]) != (3, 13, 9) or jps.__version__ != "2.0.0":
    raise unittest.SkipTest("run this module with .venv_jupedsim2 (Python 3.13.9, JuPedSim 2.0.0)")
import sim_engine  # noqa: E402


class SimEngineUnitTests(unittest.TestCase):
    def test_fds_hazard_coverage_is_checked_for_every_indoor_route_floor(self):
        route = {"waypoints": [{"floor": "floor-1"}, {"floor": "floor-2"}, {"floor": "outdoor"}]}
        self.assertEqual("fds", sim_engine.route_hazard_status(route, {"floor-1": [], "floor-2": []}))
        self.assertEqual("unknown", sim_engine.route_hazard_status(route, {"floor-1": []}))

    def test_new_block_checks_only_the_remaining_same_floor_route(self):
        person = {"x": 5.0, "y": 0.0, "floor": "floor-1", "evacuation_waypoint": 0,
                  "evacuation_waypoints": [{"x": 10.0, "y": 0.0, "floor": "floor-1"}]}
        self.assertTrue(sim_engine._route_crosses_new_block(person, [(7.0, 0.0)], "floor-1"))
        self.assertFalse(sim_engine._route_crosses_new_block(person, [(2.0, 0.0)], "floor-1"))
        self.assertFalse(sim_engine._route_crosses_new_block(person, [(7.0, 0.0)], "floor-2"))

    def test_runtime_is_exactly_pinned(self):
        self.assertEqual((3, 13, 9), tuple(sys.version_info[:3]))
        self.assertEqual("2.0.0", sim_engine.jps.__version__)

    def test_poi_selection_uses_another_recorded_destination(self):
        points = [
            {"id": "room:r1", "x": 1.0, "y": 1.0, "kind": "room"},
            {"id": "furniture:f1", "x": 2.0, "y": 1.0, "kind": "furniture"},
            {"id": "entrance:e1", "x": 3.0, "y": 1.0, "kind": "entrance"},
        ]
        chosen = sim_engine.select_destination(points, "room:r1", random.Random(4))
        self.assertIn(chosen, points[1:])
        self.assertIsNone(sim_engine.select_destination([], None, random.Random(4)))
        self.assertEqual(points[0], sim_engine.select_destination(points[:1], points[0]["id"], random.Random(4)))

    def test_poi_pool_is_shared_only_within_a_physically_connected_piece(self):
        left, right = SimpleNamespace(id="left"), SimpleNamespace(id="right")
        spawn = [
            {"piece": left, "points": [{"id": "room:a", "x": 1.0, "y": 1.0, "kind": "room"}]},
            {"piece": left, "points": [{"id": "furniture:b", "x": 2.0, "y": 1.0, "kind": "furniture"}]},
            {"piece": right, "points": [{"id": "room:c", "x": 9.0, "y": 9.0, "kind": "room"}]},
        ]
        pools = sim_engine.poi_pool_by_piece(spawn)
        self.assertEqual({"room:a", "furniture:b"}, {p["id"] for p in pools["left"]})
        self.assertEqual({"room:c"}, {p["id"] for p in pools["right"]})

    def test_legacy_wander_mode_remains_room_only_and_selectable(self):
        points = [
            {"id": "room:a", "x": 1.0, "y": 1.0, "kind": "room"},
            {"id": "furniture:b", "x": 2.0, "y": 1.0, "kind": "furniture"},
            {"id": "entrance:c", "x": 3.0, "y": 1.0, "kind": "entrance"},
        ]
        self.assertEqual(points, sim_engine.points_for_mode(points, "daily"))
        self.assertEqual([points[0]], sim_engine.points_for_mode(points, "wander"))


if __name__ == "__main__":
    unittest.main()
