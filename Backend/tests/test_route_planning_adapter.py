import unittest

from shapely.geometry import box

from app.route_planning_adapter import AStarRouteAdapter


class AStarAdapterTests(unittest.TestCase):
    def setUp(self):
        self.router = AStarRouteAdapter(cell_size=0.5)

    def test_uses_external_astar_and_returns_world_centers(self):
        poly = box(0, 0, 5, 5)
        result = self.router.find_path(poly, (0.25, 2.25), (4.75, 2.25))
        self.assertEqual(result["path"][0], (0, 4))
        self.assertEqual(result["path"][-1], (9, 4))
        self.assertEqual(result["waypoints"][0], (0.25, 2.25))
        self.assertEqual(result["waypoints"][-1], (4.75, 2.25))
        self.assertGreaterEqual(result["nodes_explored"], 1)
        self.assertGreater(result["distance_m"], 0)
        self.assertEqual(self.router.algorithm.__class__.__module__, "algorithms.a_star")

    def test_blocked_band_forces_real_astar_detour(self):
        poly = box(0, 0, 5, 5)
        clear = self.router.find_path(poly, (0.25, 2.25), (4.75, 2.25))
        blocked = [(x + 0.25, 2.25) for x in range(2, 8)]
        routed = self.router.find_path(poly, (0.25, 2.25), (4.75, 2.25), blocked)
        self.assertGreater(routed["distance_m"], clear["distance_m"])
        self.assertTrue(any(abs(y - 2.25) > 0.1 for _, y in routed["waypoints"]))

    def test_no_path_when_only_corridor_cells_are_blocked(self):
        poly = box(0, 0, 5, 0.5)
        blocked = [(x + 0.25, 0.25) for x in range(1, 9)]
        result = self.router.find_path(poly, (0.25, 0.25), (4.75, 0.25), blocked)
        self.assertEqual(result["path"], [])
        self.assertIsNone(result["distance_m"])

    def test_new_hazard_mask_reuses_geometry_without_mutating_previous_grid(self):
        poly = box(0, 0, 5, 5)
        clear, _, _, _ = self.router.build_grid(poly)
        blocked, _, _, _ = self.router.build_grid(poly, [(2.25, 2.25)])
        clear_again, _, _, _ = self.router.build_grid(poly)
        self.assertEqual(len(self.router._base_cache), 1)
        self.assertTrue(clear.is_walkable(4, 4))
        self.assertFalse(blocked.is_walkable(4, 4))
        self.assertTrue(clear_again.is_walkable(4, 4))


if __name__ == "__main__":
    unittest.main()
