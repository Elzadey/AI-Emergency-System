"""AEGIS-to-engine adapter for per-piece A* routing.

World coordinates are AEGIS plan metres (x east, y north). Grid rows increase
with world y; cells are centered at origin + (index + 0.5) * cell_size.
"""
from __future__ import annotations

import math
import sys
from pathlib import Path
from typing import Iterable

from shapely.geometry import LineString, Point

ROOT = Path(__file__).resolve().parents[2]
ENGINE = ROOT / "External_Engines" / "Emergency_Route_Planning_Engine"
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

from algorithms.a_star import AStar  # noqa: E402
from environment.cell import CellType  # noqa: E402
from environment.grid import Grid  # noqa: E402


class _FootprintGrid(Grid):
    def __init__(self, width, height, cells, polygon, origin, cell_size, edges):
        super().__init__(width, height, cells)
        self.polygon, self.origin, self.cell_size = polygon, origin, cell_size
        self.edges = edges

    def neighbors(self, x, y):
        for nx, ny in self.edges.get((x, y), ()):
            if self.is_walkable(nx, ny): yield (nx, ny)


class AStarRouteAdapter:
    def __init__(self, cell_size: float = 0.5, snap_m: float = 0.76):
        self.cell_size = float(cell_size)
        self.snap_m = float(snap_m)
        self.algorithm = AStar()
        self._cache = {}
        self._base_cache = {}
        self._path_cache = {}

    def build_grid(self, polygon, blocked_xy: Iterable[tuple[float, float]] = ()):
        base_key = (id(polygon), self.cell_size)
        base = self._base_cache.get(base_key)
        if base is None or base[0] is not polygon:
            min_x, min_y, max_x, max_y = polygon.bounds
            nx = max(1, math.ceil((max_x - min_x) / self.cell_size))
            ny = max(1, math.ceil((max_y - min_y) / self.cell_size))
            base_cells = []
            for row in range(ny):
                y = min_y + (row + 0.5) * self.cell_size
                base_cells.append([CellType.FLOOR if polygon.covers(Point(min_x + (col + 0.5) * self.cell_size, y))
                                   else CellType.WALL for col in range(nx)])
            origin = (min_x, min_y); edges = {}
            for row in range(ny):
                for col in range(nx):
                    if base_cells[row][col] != CellType.FLOOR: continue
                    source = self.cell_center((col, row), origin, self.cell_size)
                    allowed = []
                    for dx, dy in ((0, -1), (1, 0), (0, 1), (-1, 0)):
                        nx2, ny2 = col + dx, row + dy
                        if 0 <= nx2 < nx and 0 <= ny2 < ny and base_cells[ny2][nx2] == CellType.FLOOR:
                            target = self.cell_center((nx2, ny2), origin, self.cell_size)
                            if polygon.covers(LineString([source, target])): allowed.append((nx2, ny2))
                    edges[(col, row)] = allowed
            base = (polygon, base_cells, origin, nx, ny, edges)
            if len(self._base_cache) >= 32: self._base_cache.clear()
            self._base_cache[base_key] = base
        _, base_cells, origin, nx, ny, edges = base
        cells = [row[:] for row in base_cells]
        grid = _FootprintGrid(nx, ny, cells, polygon, origin, self.cell_size, edges)
        for x, y in blocked_xy:
            col, row = self.world_to_cell((x, y), origin, self.cell_size)
            if grid.in_bounds(col, row): grid.set(col, row, CellType.FIRE)
        return grid, origin, nx, ny

    @staticmethod
    def world_to_cell(xy, origin, cell_size):
        return (math.floor((xy[0] - origin[0]) / cell_size),
                math.floor((xy[1] - origin[1]) / cell_size))

    @staticmethod
    def cell_center(cell, origin, cell_size):
        return (origin[0] + (cell[0] + 0.5) * cell_size,
                origin[1] + (cell[1] + 0.5) * cell_size)

    def _snap(self, grid, xy, origin):
        cell = self.world_to_cell(xy, origin, self.cell_size)
        if grid.is_walkable(*cell): return cell
        radius = math.ceil(self.snap_m / self.cell_size)
        options = []
        for row in range(max(0, cell[1]-radius), min(grid.height, cell[1]+radius+1)):
            for col in range(max(0, cell[0]-radius), min(grid.width, cell[0]+radius+1)):
                if grid.is_walkable(col, row):
                    center = self.cell_center((col, row), origin, self.cell_size)
                    d = math.dist(center, xy)
                    if d <= self.snap_m: options.append((d, (col, row)))
        return min(options)[1] if options else None

    def find_path(self, polygon, start_xy, goal_xy, blocked_xy=()):
        blocked_key = tuple(sorted((round(x, 3), round(y, 3)) for x, y in blocked_xy))
        key = (id(polygon), blocked_key)
        cached = self._cache.get(key)
        if cached is None:
            cached = self.build_grid(polygon, blocked_key)
            if len(self._cache) >= 128: self._cache.clear()
            self._cache[key] = cached
        grid, origin, _, _ = cached
        pkey = (id(polygon), blocked_key, tuple(round(x, 4) for x in start_xy), tuple(round(x, 4) for x in goal_xy))
        if pkey in self._path_cache: return self._path_cache[pkey]
        start = self._snap(grid, start_xy, origin); goal = self._snap(grid, goal_xy, origin)
        if start is None or goal is None:
            result = {"path": [], "nodes_explored": 0, "distance_m": None}
            self._path_cache[pkey] = result
            return result
        path, nodes = self.algorithm.find_path(grid, start, goal)
        if not path:
            result = {"path": [], "nodes_explored": nodes, "distance_m": None}
            self._path_cache[pkey] = result
            return result
        world = [self.cell_center(cell, origin, self.cell_size) for cell in path]
        world[0] = (float(start_xy[0]), float(start_xy[1]))
        if len(world) > 1: world[-1] = (float(goal_xy[0]), float(goal_xy[1]))
        result = {"path": path, "waypoints": world, "nodes_explored": nodes,
                "distance_m": round((len(path)-1) * self.cell_size, 3),
                "origin": origin, "cell_size_m": self.cell_size}
        if len(self._path_cache) > 20000: self._path_cache.clear()
        self._path_cache[pkey] = result
        reverse_key = (id(polygon), blocked_key, tuple(round(x, 4) for x in goal_xy), tuple(round(x, 4) for x in start_xy))
        self._path_cache[reverse_key] = {**result, "path": list(reversed(path)), "waypoints": list(reversed(world))}
        return result
