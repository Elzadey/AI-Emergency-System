import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from shapely.geometry import LineString

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Backend"))
from app.simple_route_adapter import FloorOneRouteAdapter  # noqa: E402


class SimpleFloorOneRouteTests(unittest.TestCase):
    def make_adapter(self):
        temp = tempfile.TemporaryDirectory()
        data = Path(temp.name)
        outer = [[0, 0], [10, 0], [10, 6], [0, 6], [0, 0]]
        obstacle = [[4, 2.5], [6, 2.5], [6, 3.5], [4, 3.5], [4, 2.5]]
        (data / "walkable.json").write_text(json.dumps({
            "floors": [{"id": "floor-1", "components": [{"area_m2": 58, "polygon": [outer, obstacle]}]}],
            "exits": [{"id": "EXIT-01", "floor": "floor-1", "type": "escape_exit", "priority": 1,
                       "door": "door-1", "position": [8, 3], "outdoor_entry": [9.5, 3]}]}), encoding="utf-8")
        (data / "exits_confirmed.json").write_text(json.dumps({"floors": {"floor-1": {"confirmed": True}}, "exits": {}}), encoding="utf-8")
        (data / "building_review.json").write_text(json.dumps({"doors": {"door-1": {"type": "escape_exit"}},
            "policy": {"exit_priority": [["escape_exit"], ["main_entrance"]]}}), encoding="utf-8")
        self.addCleanup(temp.cleanup)
        return FloorOneRouteAdapter(data, 0.5)

    def test_external_astar_path_detours_around_wall_and_is_smoothed_safely(self):
        adapter = self.make_adapter()
        route = adapter.plan((2, 3))
        self.assertIsNotNone(route)
        self.assertGreater(route["distance_m"], 6.0)
        self.assertEqual("EXIT-01", route["exit_id"])
        points = route["waypoints_xy"]
        for a, b in zip(points, points[1:]):
            self.assertTrue(adapter.footprint.covers(LineString([(a["x"], a["y"]), (b["x"], b["y"])])))
        self.assertIn("Emergency_Route_Planning_Engine", Path(sys.modules["algorithms.a_star"].__file__).as_posix())

    def test_same_start_cell_reuses_external_search_and_fds_margin_blocks_exit(self):
        adapter = self.make_adapter()
        with patch.object(adapter.astar, "find_path", wraps=adapter.astar.find_path) as search:
            first = adapter.plan((2.01, 3.0))
            calls = search.call_count
            second = adapter.plan((2.10, 3.0))
            self.assertEqual(calls, search.call_count)
            self.assertNotEqual(first["waypoints_xy"][0], second["waypoints_xy"][0])
        self.assertIsNone(adapter.plan((2.0, 3.0), [(8.0, 3.0)]))

    def test_blocked_cells_are_dilated_and_route_does_not_use_them(self):
        adapter = self.make_adapter()
        blocked_xy = [(5.0, 1.0)]
        blocked = adapter._blocked_cells(blocked_xy)
        cell = adapter.world_to_cell(blocked_xy[0])
        self.assertIn((cell[0] + 1, cell[1]), blocked)
        route = adapter.plan((2, 3), blocked_xy)
        self.assertIsNotNone(route)
        self.assertFalse(set(route["path_cells"]) & blocked)
        for a, b in zip(route["waypoints_xy"], route["waypoints_xy"][1:]):
            self.assertTrue(adapter._visible((a["x"], a["y"]), (b["x"], b["y"]), adapter._grid(blocked), blocked))


if __name__ == "__main__":
    unittest.main()
