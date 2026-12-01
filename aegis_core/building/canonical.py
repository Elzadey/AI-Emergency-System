"""Convert PlanTo3D plan JSON into the canonical AEGIS building model.

PlanTo3D stores detected geometry in feet and uses a PDF-style plan coordinate
system. AEGIS stores metres, with X to the right, Y upward in the plan, and Z
as elevation. The conversion is deliberately lossless for detected geometry:
room rectangles remain separate polygons and undetected elements are reported
as missing rather than inferred.
"""

from __future__ import annotations

from math import hypot
from typing import Any

FT_TO_M = 0.3048


def _point(x: float, y: float, z: float = 0.0) -> list[float]:
    return [round(x * FT_TO_M, 6), round(y * FT_TO_M, 6), round(z * FT_TO_M, 6)]


def _rect_polygon(rect: list[float], z: float = 0.0) -> list[list[float]]:
    x0, x1, y0, y1 = rect
    return [_point(x0, y0, z), _point(x1, y0, z), _point(x1, y1, z), _point(x0, y1, z)]


def _rect_center(rect: list[float]) -> tuple[float, float]:
    return ((rect[0] + rect[1]) / 2, (rect[2] + rect[3]) / 2)


def _contains_or_near(rect: list[float], point: tuple[float, float], tolerance: float) -> bool:
    x, y = point
    return rect[0] - tolerance <= x <= rect[1] + tolerance and rect[2] - tolerance <= y <= rect[3] + tolerance


def _room_center(rects: list[list[float]]) -> tuple[float, float]:
    area = 0.0
    x_sum = 0.0
    y_sum = 0.0
    for rect in rects:
        width = max(0.0, rect[1] - rect[0])
        height = max(0.0, rect[3] - rect[2])
        weight = width * height
        x, y = _rect_center(rect)
        area += weight
        x_sum += x * weight
        y_sum += y * weight
    if area == 0:
        x, y = _rect_center(rects[0])
        return x, y
    return x_sum / area, y_sum / area


def build_canonical_building(plan: dict[str, Any], building_id: str = "AEGIS_BUILDING_001") -> dict[str, Any]:
    """Build the canonical representation from a PlanTo3D plan document."""
    floors: list[dict[str, Any]] = []
    rooms: list[dict[str, Any]] = []
    doors: list[dict[str, Any]] = []
    stairs: list[dict[str, Any]] = []
    exits: list[dict[str, Any]] = []
    floor_height_ft = float(plan.get("floor_height", 10.0))

    for floor_index, source_floor in enumerate(plan.get("floors", [])):
        floor_id = f"FLOOR_{floor_index:02d}"
        width_ft, height_ft = source_floor.get("size", [0.0, 0.0])
        elevation = floor_index * floor_height_ft
        floors.append({
            "floor_id": floor_id,
            "floor_number": int(source_floor.get("level", floor_index)),
            "elevation": round(elevation * FT_TO_M, 6),
            "floor_height": round(floor_height_ft * FT_TO_M, 6),
            "bounds": [_point(0, 0, elevation), _point(width_ft, height_ft, elevation)],
            "walkable_boundaries": [],
            "source": "PlanTo3D",
        })

        for room_index, source_room in enumerate(source_floor.get("rooms", [])):
            room_id = f"{floor_id}_ROOM_{room_index:03d}"
            rects = [list(map(float, rect)) for rect in source_room.get("rects", [])]
            if not rects:
                continue
            center_x, center_y = _room_center(rects)
            rooms.append({
                "room_id": room_id,
                "room_name": source_room.get("label") or source_room.get("type", "UNNAMED"),
                "room_type": source_room.get("type", "unknown"),
                "floor_id": floor_id,
                "polygons": [_rect_polygon(rect, elevation) for rect in rects],
                "center": _point(center_x, center_y, elevation),
                "area": round(float(source_room.get("area", 0.0)) * FT_TO_M * FT_TO_M, 6),
                "source_region": source_room.get("region"),
                "accessibility": {"accessible": None, "reason": "not_detected"},
            })

        for opening_index, opening in enumerate(source_floor.get("openings", [])):
            rect = list(map(float, opening.get("rect", [])))
            if len(rect) != 4:
                continue
            x, y = _rect_center(rect)
            opening_type = opening.get("type", "opening")
            opening_id = f"{floor_id}_{opening_type.upper()}_{opening_index:03d}"
            entry = {
                "door_id": opening_id,
                "floor_id": floor_id,
                "position": _point(x, y, elevation),
                "width": round((rect[1] - rect[0] if opening.get("axis") == "x" else rect[3] - rect[2]) * FT_TO_M, 6),
                "orientation": opening.get("axis"),
                "state": "open",
                "connected_rooms": [],
                "source_rect": _rect_polygon(rect, elevation),
                "source": "PlanTo3D",
            }
            if opening_type == "door":
                doors.append(entry)
                on_boundary = abs(rect[0]) < 1e-6 or abs(rect[1] - width_ft) < 1e-6 or abs(rect[2]) < 1e-6 or abs(rect[3] - height_ft) < 1e-6
                if on_boundary:
                    exits.append({
                        "exit_id": f"{floor_id}_EXIT_{len(exits):03d}",
                        "position": _point(x, y, elevation),
                        "floor_id": floor_id,
                        "connected_door": opening_id,
                        "availability": "available",
                        "accessibility": {"accessible": None, "reason": "not_detected"},
                        "source": "boundary_door_detected",
                    })
            elif opening_type == "stair":
                stairs.append({"stair_id": opening_id, "floor_id": floor_id, "position": _point(x, y, elevation), "source": "PlanTo3D"})

    building = {
        "building_id": building_id,
        "building_name": "PlanTo3D building",
        "units": "meters",
        "coordinate_system": "AEGIS_LOCAL_XY",
        "axis": {"x": "plan right", "y": "plan up", "z": "floor elevation"},
        "world_origin": [0.0, 0.0, 0.0],
        "rotation_degrees": 0.0,
        "source": {"engine": "PlanTo3D", "source": plan.get("source"), "source_units": plan.get("units")},
        "floors": floors,
        "rooms": rooms,
        "doors": doors,
        "stairs": stairs,
        "exits": exits,
        "obstacles": [],
        "missing_elements": ["corridors" if not any(r.get("room_type") == "corridor" for r in rooms) else None, "stairs" if not stairs else None],
    }
    building["missing_elements"] = [item for item in building["missing_elements"] if item]
    building["navigation_graph"] = build_navigation_graph(building)
    return building


def build_navigation_graph(building: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    """Create a conservative graph using room/door containment and exits."""
    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, Any]] = []
    room_by_id = {room["room_id"]: room for room in building["rooms"]}
    for room in building["rooms"]:
        nodes.append({"node_id": room["room_id"], "kind": "room", "floor_id": room["floor_id"], "position": room["center"]})

    for door in building["doors"]:
        node_id = door["door_id"]
        nodes.append({"node_id": node_id, "kind": "door", "floor_id": door["floor_id"], "position": door["position"]})
        px, py = door["position"][0] / FT_TO_M, door["position"][1] / FT_TO_M
        connected: list[str] = []
        for room in building["rooms"]:
            if room["floor_id"] != door["floor_id"]:
                continue
            for polygon in room["polygons"]:
                rect = [polygon[0][0] / FT_TO_M, polygon[1][0] / FT_TO_M, polygon[0][1] / FT_TO_M, polygon[2][1] / FT_TO_M]
                if _contains_or_near(rect, (px, py), 0.3):
                    connected.append(room["room_id"])
                    break
        door["connected_rooms"] = connected
        for room_id in connected:
            room = room_by_id[room_id]
            distance = hypot(room["center"][0] - door["position"][0], room["center"][1] - door["position"][1])
            edge = {"source": room_id, "target": node_id, "distance": round(distance, 6), "width": door["width"], "floor_id": door["floor_id"], "traversal_cost": round(distance, 6), "accessibility": door["state"] == "open", "hazard_status": "clear", "crowd_density": 0.0}
            edges.extend([edge, {**edge, "source": node_id, "target": room_id}])

    exit_by_door = {exit_item["connected_door"]: exit_item for exit_item in building["exits"]}
    for door_id, exit_item in exit_by_door.items():
        nodes.append({"node_id": exit_item["exit_id"], "kind": "exit", "floor_id": exit_item["floor_id"], "position": exit_item["position"]})
        edges.append({"source": door_id, "target": exit_item["exit_id"], "distance": 0.0, "width": 0.0, "floor_id": exit_item["floor_id"], "traversal_cost": 0.0, "accessibility": True, "hazard_status": "clear", "crowd_density": 0.0})
    return {"nodes": nodes, "edges": edges}
