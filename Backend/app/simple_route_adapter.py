"""Single-floor occupancy-grid adapter for the external A* engine."""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

from shapely.geometry import LineString, Point, Polygon
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parents[2]
ENGINE = ROOT / "External_Engines" / "Emergency_Route_Planning_Engine"
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

from algorithms.a_star import AStar  # noqa: E402
from environment.cell import CellType  # noqa: E402
from environment.grid import Grid  # noqa: E402


class _Grid(Grid):
    def __init__(self, width, height, cells, footprint, origin, cell_size, edges):
        super().__init__(width, height, cells)
        self.footprint, self.origin, self.cell_size = footprint, origin, cell_size
        self.edges = edges

    def neighbors(self, x, y):
        for nx, ny in self.edges.get((x, y), ()):
            if self.is_walkable(nx, ny):
                yield nx, ny


class FloorOneRouteAdapter:
    """Rasterize walkable.json once; overlay each FDS mask and run external A*."""

    def __init__(self, data_dir: Path, cell_size: float = 0.5):
        self.data_dir = Path(data_dir)
        self.cell_size = float(cell_size)
        walkable = json.loads((self.data_dir / "walkable.json").read_text(encoding="utf-8"))
        confirmed = json.loads((self.data_dir / "exits_confirmed.json").read_text(encoding="utf-8"))
        review = json.loads((self.data_dir / "building_review.json").read_text(encoding="utf-8"))
        floor = next((f for f in walkable["floors"] if f["id"] == "floor-1"), None)
        if floor is None or not confirmed.get("floors", {}).get("floor-1", {}).get("confirmed"):
            raise ValueError("floor-1 is not confirmed in exits_confirmed.json")
        polys = []
        for component in floor.get("components", []):
            if component.get("area_m2", 0) <= 0:
                continue
            raw = Polygon(component["polygon"][0], component["polygon"][1:]).buffer(0)
            cleaned = raw.buffer(-0.04).buffer(0.04).simplify(0.02).buffer(0)
            parts = [cleaned] if cleaned.geom_type == "Polygon" else [g for g in getattr(cleaned, "geoms", []) if g.geom_type == "Polygon"]
            parts = [g for g in parts if g.area > 1.0]
            if parts:
                largest = max(parts, key=lambda g: g.area)
                polys.append(Polygon(largest.exterior, [h for h in largest.interiors if Polygon(h).area > 0.05]))
        self.footprint = unary_union(polys).buffer(0)
        if self.footprint.is_empty:
            raise ValueError("walkable.json contains no floor-1 occupancy geometry")
        min_x, min_y, max_x, max_y = self.footprint.bounds
        self.origin = (min_x, min_y)
        self.width = max(1, math.ceil((max_x - min_x) / self.cell_size))
        self.height = max(1, math.ceil((max_y - min_y) / self.cell_size))
        base_cells = []
        for row in range(self.height):
            y = min_y + (row + 0.5) * self.cell_size
            base_cells.append([CellType.FLOOR if self.footprint.covers(
                Point(min_x + (col + 0.5) * self.cell_size, y)) else CellType.WALL
                for col in range(self.width)])
        self.base_cells = base_cells
        self.astar = AStar()
        priorities = {kind: index for index, group in enumerate(
            review.get("policy", {}).get("exit_priority", []), 1) for kind in group}
        self.exits = []
        for item in walkable.get("exits", []):
            if item.get("floor") != "floor-1" or not item.get("outdoor_entry"):
                continue
            door_type = review.get("doors", {}).get(item.get("door"), {}).get("type")
            if door_type != item.get("type") or priorities.get(door_type) != item.get("priority"):
                continue
            cell = self.nearest_walkable(self.world_to_cell(item["position"]), base_cells, max_radius=4)
            if cell is not None:
                self.exits.append({"id": item["id"], "cell": cell, "position": item["position"][:2],
                                   "type": item.get("type")})
        if not self.exits:
            raise ValueError("no reviewed floor-1 exits could be mapped to walkable cells")
        self.exit_markers = [{"id": e["id"], "x": round(self.cell_center(e["cell"])[0], 3),
                              "y": round(self.cell_center(e["cell"])[1], 3), "floor": "floor-1"}
                             for e in self.exits]
        self._plan_cache = {}
        self._grid_cache = {}
        self._allowed_cache = {}

    def world_to_cell(self, xy):
        return (math.floor((float(xy[0]) - self.origin[0]) / self.cell_size),
                math.floor((float(xy[1]) - self.origin[1]) / self.cell_size))

    def cell_center(self, cell):
        return (self.origin[0] + (cell[0] + 0.5) * self.cell_size,
                self.origin[1] + (cell[1] + 0.5) * self.cell_size)

    @staticmethod
    def nearest_walkable(cell, cells, max_radius=2):
        width, height = len(cells[0]), len(cells)
        if 0 <= cell[0] < width and 0 <= cell[1] < height and cells[cell[1]][cell[0]] == CellType.FLOOR:
            return cell
        choices = []
        for radius in range(1, max_radius + 1):
            for row in range(max(0, cell[1]-radius), min(height, cell[1]+radius+1)):
                for col in range(max(0, cell[0]-radius), min(width, cell[0]+radius+1)):
                    if cells[row][col] == CellType.FLOOR:
                        choices.append((abs(col-cell[0]) + abs(row-cell[1]), (col, row)))
            if choices:
                return min(choices)[1]
        return None

    def _blocked_cells(self, blocked_xy):
        blocked = set()
        for xy in blocked_xy or ():
            cell = self.world_to_cell(xy)
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    candidate = (cell[0] + dx, cell[1] + dy)
                    if 0 <= candidate[0] < self.width and 0 <= candidate[1] < self.height:
                        blocked.add(candidate)
        return frozenset(blocked)

    def _grid(self, blocked, allowed_polygon=None):
        grid_key = (blocked, id(allowed_polygon) if allowed_polygon is not None else None)
        cached = self._grid_cache.get(grid_key)
        if cached is not None:
            return cached
        allowed_key = id(allowed_polygon) if allowed_polygon is not None else None
        allowed_base = self._allowed_cache.get(allowed_key)
        footprint = allowed_polygon if allowed_polygon is not None else self.footprint
        if allowed_base is None:
            base = [row[:] for row in self.base_cells]
            if allowed_polygon is not None:
                for row in range(self.height):
                    y = self.origin[1] + (row + 0.5) * self.cell_size
                    for col in range(self.width):
                        if base[row][col] == CellType.FLOOR and not allowed_polygon.covers(
                            Point(self.origin[0] + (col + 0.5) * self.cell_size, y)):
                            base[row][col] = CellType.WALL
            edges = {}
            for row in range(self.height):
                y = self.origin[1] + (row + 0.5) * self.cell_size
                for col in range(self.width):
                    if base[row][col] != CellType.FLOOR:
                        continue
                    source = (self.origin[0] + (col + 0.5) * self.cell_size, y)
                    allowed = []
                    for dx, dy in ((0, -1), (1, 0), (0, 1), (-1, 0)):
                        nx, ny = col + dx, row + dy
                        if 0 <= nx < self.width and 0 <= ny < self.height and base[ny][nx] == CellType.FLOOR:
                            target = (self.origin[0] + (nx + 0.5) * self.cell_size,
                                      self.origin[1] + (ny + 0.5) * self.cell_size)
                            if footprint.covers(LineString([source, target])):
                                allowed.append((nx, ny))
                    edges[(col, row)] = tuple(allowed)
            allowed_base = (base, edges)
            if len(self._allowed_cache) > 32:
                self._allowed_cache.clear()
            self._allowed_cache[allowed_key] = allowed_base
        base_cells, edges = allowed_base
        cells = [row[:] for row in base_cells]
        for x, y in blocked:
            if 0 <= x < self.width and 0 <= y < self.height:
                cells[y][x] = CellType.FIRE
        grid = _Grid(self.width, self.height, cells, footprint, self.origin, self.cell_size, edges)
        if len(self._grid_cache) > 8:
            self._grid_cache.clear()
        self._grid_cache[grid_key] = grid
        return grid

    def _visible(self, a, b, grid, blocked):
        ca, cb = self.world_to_cell(a), self.world_to_cell(b)
        count = max(1, math.ceil(math.dist(a, b) / (self.cell_size * 0.2)))
        if not grid.footprint.covers(LineString([a, b])):
            return False
        for i in range(count + 1):
            f = i / count
            cell = self.world_to_cell((a[0] + (b[0]-a[0])*f, a[1] + (b[1]-a[1])*f))
            if cell in blocked or not grid.is_walkable(*cell):
                return False
        return ca not in blocked and cb not in blocked

    def _smooth(self, points, grid, blocked):
        if len(points) < 3:
            return points
        result, index = [points[0]], 0
        while index < len(points) - 1:
            end = len(points) - 1
            while end > index + 1 and not self._visible(points[index], points[end], grid, blocked):
                end -= 1
            result.append(points[end]); index = end
        return result

    def plan(self, start_xy, blocked_xy=(), allowed_polygon=None):
        blocked = self._blocked_cells(blocked_xy)
        start = self.world_to_cell(start_xy)
        grid = self._grid(blocked, allowed_polygon)
        if not grid.is_walkable(*start) or start in blocked:
            return None
        key = (start, blocked, id(allowed_polygon) if allowed_polygon is not None else None)
        if key in self._plan_cache:
            cached = self._plan_cache[key]
            if cached is None:
                return None
            current = (float(start_xy[0]), float(start_xy[1]))
            center = self.cell_center(start)
            if not grid.footprint.covers(LineString([current, center])):
                return None
            result = {**cached, "waypoints_xy": [{"x": round(current[0], 3), "y": round(current[1], 3)},
                                                   *cached["waypoints_xy"]]}
            return result
        choices = []
        for exit_data in self.exits:
            goal = exit_data["cell"]
            # A fire-dilated exit is unavailable; never snap around its blocked cell.
            if goal in blocked:
                continue
            if not grid.is_walkable(*goal):
                goal = self.nearest_walkable(goal, grid.cells, max_radius=4)
            if goal is None:
                continue
            if goal in blocked:
                continue
            path, explored = self.astar.find_path(grid, start, goal)
            if not path:
                continue
            points = [self.cell_center(cell) for cell in path]
            points[-1] = self.cell_center(goal)
            points = self._smooth(points, grid, blocked)
            choices.append((len(path) * self.cell_size, exit_data, path, points, explored))
        if not choices:
            self._plan_cache[key] = None
            return None
        distance, exit_data, path, points, explored = min(choices, key=lambda item: (item[0], item[1]["id"]))
        result = {"exit_id": exit_data["id"], "distance_m": round(distance, 3),
                  "path_cells": list(path), "blocked_cells": blocked,
                  "waypoints_xy": [{"x": round(x, 3), "y": round(y, 3)} for x, y in points],
                  "nodes_explored": explored}
        if len(self._plan_cache) > 20000:
            self._plan_cache.clear()
        self._plan_cache[key] = result
        current = (float(start_xy[0]), float(start_xy[1]))
        center = self.cell_center(start)
        if not grid.footprint.covers(LineString([current, center])):
            return None
        return {**result, "waypoints_xy": [{"x": round(current[0], 3), "y": round(current[1], 3)},
                                             *result["waypoints_xy"]]}

    def remaining_blocked(self, path_cells, blocked_xy):
        return bool(set(path_cells) & set(self._blocked_cells(blocked_xy)))
