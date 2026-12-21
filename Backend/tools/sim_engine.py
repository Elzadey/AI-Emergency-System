"""AEGIS live human simulation engine (runs as its own process, started by the backend).

People use reviewed, floor-one-only geometry and room/furniture/entrance points of interest.
The daily mode moves between those points and dwells there; the previous random-room
wander mode remains selectable. One JSON line per 0.1 simulated seconds goes to stdout.
Only Python 3.13.9 with JuPedSim 2.0.0 is accepted.

  python Backend/tools/sim_engine.py --selftest          # 3 s check that the engine really moves people on this machine
  python Backend/tools/sim_engine.py --agents 30         # live (normally started by the backend)
"""
import argparse, json, math, queue, random, sys, threading, time
from collections import Counter
from pathlib import Path

D = Path(__file__).resolve().parents[1] / "data" / "building"
sys.path.insert(0, str(D.parent.parent))
from app.route_planning_adapter import AStarRouteAdapter
from app.simple_route_adapter import FloorOneRouteAdapter
TICK = 0.1            # seconds of simulated time per output frame (10 Hz)
DT = 0.1              # 10 Hz JuPedSim step, matching the live output tick
EXPECTED_JPS = "2.0.0"
EXPECTED_PYTHON = (3, 13, 9)
# Multi-floor routing is intentionally retained but disabled for the simple floor-1 phase.
ENABLE_MULTIFLOOR_ROUTING = False


def out(obj):
    sys.stdout.write(json.dumps(obj, separators=(",", ":")) + "\n"); sys.stdout.flush()


def fail(msg):
    out({"type": "error", "message": msg}); sys.exit(1)


try:
    import jupedsim as jps
    from shapely.geometry import Polygon, Point, LineString
    from shapely.ops import nearest_points, unary_union
    from shapely.prepared import prep
except Exception as e:                                  # noqa
    fail(f"cannot import jupedsim / shapely in {sys.executable}: {e}")
V2 = hasattr(jps, "GeometryBuilder")
if tuple(sys.version_info[:3]) != EXPECTED_PYTHON:
    fail(f"Python {'.'.join(map(str, EXPECTED_PYTHON))} required for JuPedSim {EXPECTED_JPS}; got {sys.version.split()[0]} at {sys.executable}")
if getattr(jps, "__version__", None) != EXPECTED_JPS or not V2:
    fail(f"JuPedSim {EXPECTED_JPS} required; got {getattr(jps, '__version__', 'unknown')} at {sys.executable}")


def clean(poly):
    """a polygon JuPedSim accepts: no slivers narrower than 8 cm, no tiny holes"""
    p = poly.buffer(0).buffer(-0.04).buffer(0.04).simplify(0.02)
    parts = [g for g in ([p] if p.geom_type == "Polygon" else list(p.geoms)) if g.area > 1.0]
    if not parts:
        return None
    g = max(parts, key=lambda q: q.area)
    return Polygon(g.exterior, [h for h in g.interiors if Polygon(h).area > 0.05])


def vec(v):
    try:
        return float(v[0]), float(v[1])
    except Exception:
        return float(v.x), float(v.y)


class Piece:
    """one connected, assumption-free walkable piece with its own JuPedSim simulation"""
    def __init__(self, pid, poly, z):
        self.id, self.poly, self.z = pid, poly, z
        self.cover = prep(poly.buffer(0.02))   # built once: buffering the whole polygon for every person every tick made 100 agents very slow
        gb = jps.GeometryBuilder()
        self.region = gb.add_region(boundary=[tuple(c) for c in poly.exterior.coords], holes=[[tuple(c) for c in h.coords] for h in poly.interiors], height=z)
        self.sim = jps.Simulation(model=jps.CollisionFreeSpeedModel(), geometry=gb.build(), dt=DT)

    def add(self, pos, goal, speed):
        return self.sim.add_agent(self.region.at(*pos), steer_to=self.region.at(*goal), state=jps.CollisionFreeSpeedModelState(desired_speed=speed, radius=0.2))

    def steer(self, h, goal):
        self.sim.agent(h.id if hasattr(h, "id") else h).reroute(steer_to=self.region.at(*goal))

    def speed(self, h, v):
        self.sim.agent(h.id if hasattr(h, "id") else h).state.desired_speed = v

    def read(self, h):                                            # -> x, y, yaw
        a = self.sim.agent(h.id if hasattr(h, "id") else h); loc = a.location
        try:
            o = vec(a.state.orientation)
        except Exception:
            o = (1.0, 0.0)
        return loc.x, loc.y, math.atan2(o[1], o[0])

    def step(self, n):
        self.sim.iterate(n)

    def remove(self, h):
        self.sim.mark_agent_for_removal(h.id if hasattr(h, "id") else h)


def rings_polygon(rings):
    return Polygon(rings[0], rings[1:])


def assumed_link_barrier(link):
    """Recreate the exact strip used for a walkable.json auto-link."""
    p, q = link["from"], link["to"]
    dx, dy = q[0] - p[0], q[1] - p[1]
    length = math.hypot(dx, dy) or 1e-6
    ux, uy = dx / length, dy / length
    width = 0.9 if link["kind"] == "auto_door" else 1.5
    line = LineString([(p[0] - ux * 0.2, p[1] - uy * 0.2),
                       (q[0] + ux * 0.2, q[1] + uy * 0.2)])
    return line.buffer(width / 2, cap_style="flat").buffer(0.02)


def select_destination(points, current_id, rng):
    """Choose another recorded POI, or stay if a region has only one POI."""
    choices = [p for p in points if p["id"] != current_id]
    return rng.choice(choices) if choices else (points[0] if points else None)


def select_spawn_room(rooms, rng):
    """Area-weighted placement, using only spawn room polygons already in walkable.json."""
    if not rooms:
        return None
    return rng.choices(rooms, weights=[max(0.01, r["room"]["area_m2"]) for r in rooms], k=1)[0]


def poi_pool_by_piece(spawn):
    """Collect a bounded shared set of recorded targets for each walkable piece.

    JuPedSim builds a floor field for each distinct steer-to target. Feeding it
    every furniture point creates hundreds of fields per piece and dominates
    each step with 100 agents. A spatially spread set keeps daily movement
    varied while allowing agents to reuse the same eight fields.
    """
    pools, seen = {}, {}
    for location in spawn:
        piece_id = location["piece"].id
        pool = pools.setdefault(piece_id, [])
        keys = seen.setdefault(piece_id, set())
        for point in location["points"]:
            key = (round(point["x"], 2), round(point["y"], 2))
            if key not in keys:
                pool.append(point)
                keys.add(key)
    limit = 8
    for piece_id, pool in pools.items():
        if len(pool) > limit:
            last = len(pool) - 1
            indices = [round(i * last / (limit - 1)) for i in range(limit)]
            pools[piece_id] = [pool[i] for i in indices]
    return pools


def points_for_mode(points, mode):
    """Daily mode uses all recorded POIs; legacy wander still randomizes room targets."""
    return points if mode == "daily" else [point for point in points if point["kind"] == "room"]


def _geometry_parts(g):
    if g.is_empty:
        return []
    if g.geom_type == "Polygon":
        return [g]
    return [part for part in getattr(g, "geoms", []) if part.geom_type == "Polygon"]


def build_floor_one(data_dir=D):
    """Build floor-one JuPedSim pieces with every flagged assumed link removed."""
    W = json.loads((data_dir / "walkable.json").read_text(encoding="utf-8"))
    rooms_data = json.loads((data_dir / "rooms.json").read_text(encoding="utf-8"))
    furniture = json.loads((data_dir / "furniture.json").read_text(encoding="utf-8"))
    review = json.loads((data_dir / "building_review.json").read_text(encoding="utf-8"))
    entrances_doc = json.loads((data_dir / "entrances.json").read_text(encoding="utf-8"))
    floor = next((f for f in W["floors"] if f["id"] == "floor-1"), None)
    if floor is None:
        raise ValueError("walkable.json has no floor-1")
    priority_by_type = {kind: n for n, group in enumerate(review.get("policy", {}).get("exit_priority", []), 1) for kind in group}
    exits = [e for e in W["exits"] if e["floor"] == "floor-1"]
    for e in exits:
        reviewed = review.get("doors", {}).get(e["door"], {}).get("type")
        priority = priority_by_type.get(reviewed)
        if reviewed != e["type"] or priority != e["priority"]:
            raise ValueError(f"walkable exit {e['id']} conflicts with building_review.json exit policy")

    links = [link for link in W.get("auto_links", []) if link["floor"] == "floor-1"]
    elevation = floor["elevation"]
    phantom_ids = {r["id"] for r in W.get("phantom_rooms", []) if r["floor"] == "floor-1"}
    room_shapes = {r["id"]: Polygon(r["polygon"]).buffer(0) for r in rooms_data
                   if r["floor"] == "floor-1" and r["id"] not in phantom_ids}
    room_sources = {r["id"]: r for r in rooms_data if r["floor"] == "floor-1"}

    # Rebuild from source room polygons and reviewed doors, then add named
    # scenario connectors from walkable.json. These are explicit simulation
    # assumptions, not confirmed physical doors.
    bridge_shapes = []
    for door in W.get("doors", []):
        if door.get("floor") != "floor-1":
            continue
        reviewed_type = review.get("doors", {}).get(door["id"], {}).get("type", "normal")
        if reviewed_type != door.get("type", "normal"):
            raise ValueError(f"door {door['id']} conflicts with building_review.json")
        if reviewed_type == "ignore":
            continue
        neighbor_ids = [rid for rid in door.get("rooms", []) if rid in room_shapes]
        if len(neighbor_ids) < 2 and reviewed_type not in ("escape_exit", "main_entrance"):
            continue
        center = Point(door["position"][:2])
        for room_id in neighbor_ids:
            room_poly = room_shapes[room_id]
            nearest = nearest_points(room_poly, center)[0]
            dx, dy = nearest.x - center.x, nearest.y - center.y
            length = math.hypot(dx, dy)
            if length < 1e-6:
                bridge_shapes.append(center.buffer(0.405))
                continue
            end = (nearest.x + dx / length * 0.18, nearest.y + dy / length * 0.18)
            bridge_shapes.append(LineString([center, end]).buffer(0.45, cap_style="flat"))
            bridge_shapes.append(center.buffer(0.405))
    for link in links:
        bridge_shapes.append(assumed_link_barrier(link))
    outdoors = [rings_polygon(item["polygon"]).buffer(0) for item in W.get("outdoor", [])]
    outdoor_by_exit = {}
    assemblies = {item["id"]: item["center"] for item in W.get("assembly_points", [])}
    for exit_data in exits:
        entry = Point(exit_data["outdoor_entry"])
        candidates = [shape for shape in outdoors if shape.buffer(0.05).covers(entry)]
        if not candidates:
            continue
        path = min(candidates, key=lambda shape: shape.distance(entry))
        bridge_shapes.append(path)
        bridge_shapes.append(LineString([tuple(exit_data["position"]), tuple(exit_data["outdoor_entry"])]).buffer(0.6))
        assembly_id = exit_data.get("assembly")
        if assembly_id in assemblies:
            outdoor_by_exit[exit_data["id"]] = {"exit": exit_data["id"], "position": exit_data["position"],
                "assembly": assembly_id, "target": assemblies[assembly_id]}
    true_walkable = unary_union(list(room_shapes.values()) + bridge_shapes).buffer(0.03).buffer(-0.03).buffer(0)

    raw_parts = [part for part in sorted(_geometry_parts(true_walkable), key=lambda p: -p.area) if part.area >= 1.0]
    raw_rooms_by_part = {i: set() for i in range(1, len(raw_parts) + 1)}
    spawn_rooms = [r for r in W["spawn_rooms"] if r["floor"] == "floor-1"]
    raw_part_by_room = {}
    for room in spawn_rooms:
        shape = rings_polygon(room["polygon"]).buffer(0)
        overlaps = [(shape.intersection(raw).area, i) for i, raw in enumerate(raw_parts, 1)]
        overlaps = [(area, i) for area, i in overlaps if area > 0.2]
        if overlaps:
            _, raw_idx = max(overlaps, key=lambda item: item[0])
            raw_part_by_room[room["room"]] = raw_idx
            raw_rooms_by_part[raw_idx].add(room["room"])

    raw_exits_by_part = {i: [] for i in range(1, len(raw_parts) + 1)}
    for exit_data in exits:
        point = Point(exit_data["position"][:2])
        candidates = [i for i, raw in enumerate(raw_parts, 1) if raw.buffer(0.75).covers(point)
                      or bool(raw_rooms_by_part[i].intersection(exit_data.get("rooms", [])))]
        if candidates:
            raw_exits_by_part[min(candidates, key=lambda i: raw_parts[i - 1].distance(point))].append(exit_data["id"])
    unreachable = sorted(room_id for room_id, raw_idx in raw_part_by_room.items()
                         if not raw_exits_by_part[raw_idx])

    pieces, skipped = [], []
    engine_skipped_rooms = set()
    for part_idx, raw in enumerate(raw_parts, 1):
        try:
            poly = clean(raw)
            if poly is None:
                continue
            piece = Piece(f"floor-1-reviewed-{part_idx:02d}", poly, elevation)
            piece.floor = "floor-1"
            piece.source_component = piece.id
            piece.geometry_part = part_idx
            piece.room_ids = {rid for rid, room_poly in room_shapes.items()
                              if poly.intersection(room_poly).area > 0.2}
            pieces.append(piece)
        except Exception as exc:  # noqa: BLE001
            skipped.append(f"floor-1 real component {part_idx}: {exc}")
            engine_skipped_rooms.update(raw_rooms_by_part[part_idx])
    if not pieces:
        raise ValueError("no floor-1 walkable pieces could be built: " + "; ".join(skipped[:3]))

    exit_priority = {e["id"]: e["priority"] for e in exits}
    exits_by_piece = {p.id: raw_exits_by_part[p.geometry_part] for p in pieces}

    furniture_by_room, entrance_by_room = {}, {}
    for item in furniture:
        if item.get("floor") == "floor-1" and item.get("room"):
            furniture_by_room.setdefault(item["room"], []).append(item)
    review_doors = review.get("doors", {})
    for entry in entrances_doc.get("entrances", []):
        door = review_doors.get(entry.get("door"), {})
        if entry.get("floor") == "floor-1" and door.get("type") not in (None, "ignore"):
            entrance_by_room.setdefault(entry.get("room"), []).append(entry)

    spawn = []
    for room in W["spawn_rooms"]:
        if room["floor"] != "floor-1":
            continue
        room_shape = rings_polygon(room["polygon"]).buffer(0)
        raw_idx = raw_part_by_room.get(room["room"])
        overlaps = [(room_shape.intersection(p.poly).area, p) for p in pieces
                    if p.geometry_part == raw_idx]
        overlaps = [(area, p) for area, p in overlaps if area > 0.2]
        if not overlaps:
            continue
        _, piece = max(overlaps, key=lambda item: item[0])
        safe_room = room_shape.intersection(piece.poly).buffer(-0.05)
        if safe_room.is_empty or safe_room.area < 0.2:
            continue
        data_room = room_sources.get(room["room"], {})
        raw_walk_point = data_room.get("walk_point", room_shape.representative_point().coords[0])
        walk_point = Point(raw_walk_point[:2])
        if not safe_room.covers(walk_point):
            walk_point = safe_room.representative_point()
        base_point = {"id": "room:" + room["room"], "x": walk_point.x, "y": walk_point.y,
                      "kind": "room", "room": room["room"]}
        points, point_keys = [base_point], {(round(walk_point.x, 2), round(walk_point.y, 2))}

        # Furniture centres and extents come directly from furniture.json. Pick a nearby
        # free point in the same room; if no safe perimeter point exists, omit that POI.
        for item in furniture_by_room.get(room["room"], []):
            box = item.get("bbox") or []
            if len(box) < 2:
                continue
            (xmin, ymin), (xmax, ymax) = box[0][:2], box[1][:2]
            cx, cy = item.get("center", [(xmin + xmax) / 2, (ymin + ymax) / 2])[:2]
            candidates = [(xmin - 0.35, cy), (xmax + 0.35, cy), (cx, ymin - 0.35), (cx, ymax + 0.35)]
            valid = [(x, y) for x, y in candidates if safe_room.covers(Point(x, y)) and piece.poly.buffer(-0.25).covers(Point(x, y))]
            if not valid:
                continue
            x, y = min(valid, key=lambda xy: math.dist((cx, cy), xy))
            key = (round(x, 2), round(y, 2))
            if key not in point_keys:
                points.append({"id": "furniture:" + item["id"], "x": x, "y": y,
                               "kind": "furniture", "room": room["room"]})
                point_keys.add(key)

        for entry in entrance_by_room.get(room["room"], []):
            x, y = entry["inside"][:2]
            point = Point(x, y)
            if safe_room.covers(point) and piece.poly.buffer(-0.25).covers(point):
                key = (round(x, 2), round(y, 2))
                if key not in point_keys:
                    points.append({"id": "entrance:" + entry["id"], "x": x, "y": y,
                                   "kind": "entrance", "room": room["room"]})
                    point_keys.add(key)
        record = {"room": room, "shape": safe_room, "piece": piece, "points": points}
        spawn.append(record)

    # Separate topology unreachable through reviewed doors from pieces JuPedSim could not build.
    pieces_with_exits = {piece.id: exits_by_piece[piece.id] for piece in pieces if exits_by_piece[piece.id]}
    link_records = [{"id": f"floor-1:auto-{i:02d}", "kind": link["kind"],
                     "from": link["from"], "to": link["to"], "gap_m": link["gap_m"],
                     "rooms_joined": link.get("rooms_joined", [])} for i, link in enumerate(links, 1)]
    evacuation_routes = {piece.id: [outdoor_by_exit[exit_id] for exit_id in exits_by_piece[piece.id]
                                    if exit_id in outdoor_by_exit] for piece in pieces}
    topology = {"floor": "floor-1", "assumed_links_excluded": 0,
                "scenario_links_used": len(link_records), "scenario_connectors": link_records,
                "evacuation_routes_by_piece": evacuation_routes,
                "assumed_link_ids": [link["id"] for link in link_records],
                "assumed_links_on_other_floors_not_simulated": len(W.get("auto_links", [])) - len(links),
                "exit_priority_by_exit": exit_priority, "pieces_with_approved_exits": pieces_with_exits,
                "unreachable_room_ids": unreachable, "unreachable_room_count": len(unreachable),
                "rooms_omitted_by_engine_geometry": sorted(engine_skipped_rooms)}
    return pieces, spawn, topology, skipped


def build_building(data_dir=D):
    """Build the reviewed three-floor building and its recorded outdoor routes."""
    W = json.loads((data_dir / "walkable.json").read_text(encoding="utf-8"))
    room_sources = {r["id"]: r for r in json.loads((data_dir / "rooms.json").read_text(encoding="utf-8"))}
    furniture = json.loads((data_dir / "furniture.json").read_text(encoding="utf-8"))
    review = json.loads((data_dir / "building_review.json").read_text(encoding="utf-8"))
    entrances = json.loads((data_dir / "entrances.json").read_text(encoding="utf-8")).get("entrances", [])
    floors = {f["id"]: f for f in W["floors"]}
    assemblies = {a["id"]: a for a in W.get("assembly_points", [])}
    phantom_ids = {r["id"] for r in W.get("phantom_rooms", [])}
    source_shapes = {}
    source_records = {}

    for floor_id, floor in floors.items():
        shapes, records = [], []
        # Reconstruct from the IFC-derived room surfaces and recorded doors.
        # walkable.json components also contain auto-repair links; those straight
        # links can cross real walls, so they must not become pedestrian floor.
        floor_rooms = {rid: rec for rid, rec in room_sources.items()
                       if rec.get("floor") == floor_id and rid not in phantom_ids}
        room_shapes = {rid: Polygon(rec["polygon"]).buffer(0)
                       for rid, rec in floor_rooms.items()}
        for rid, shape in room_shapes.items():
            if shape.is_empty or shape.area < 0.5:
                continue
            shapes.append(shape)
            records.append({"id": rid, "floor": floor_id, "shape": shape,
                            "rooms": {rid}, "exits": set(), "portals": set(), "assembly": set()})

        for door in W.get("doors", []):
            if door.get("floor") != floor_id or door.get("type") == "ignore":
                continue
            neighbors = [room_shapes[rid] for rid in door.get("rooms", []) if rid in room_shapes]
            if len(neighbors) < 2:
                continue
            center = Point(door["position"][:2])
            bridge_shapes = []
            for room_shape in neighbors:
                if room_shape.distance(center) > 1.5:
                    continue
                boundary_point = nearest_points(room_shape, center)[0]
                dx, dy = boundary_point.x - center.x, boundary_point.y - center.y
                length = math.hypot(dx, dy)
                if length < 1e-6:
                    bridge_shapes.append(center.buffer(0.405))
                else:
                    end = (boundary_point.x + dx / length * 0.18,
                           boundary_point.y + dy / length * 0.18)
                    bridge_shapes.append(LineString([center.coords[0], end]).buffer(0.45, cap_style="flat"))
            if bridge_shapes:
                passage = unary_union(bridge_shapes + [center.buffer(0.405)])
                shapes.append(passage)
                records.append({"id": "door:" + door["id"], "floor": floor_id, "shape": passage,
                                "rooms": set(door.get("rooms", [])), "exits": set(),
                                "portals": set(), "assembly": set()})

        if floor_id == "floor-1":
            for zone in W.get("outdoor", []):
                shape = rings_polygon(zone["polygon"]).buffer(0)
                if shape.is_empty or shape.area < 1.0:
                    continue
                shapes.append(shape)
                records.append({"id": zone["id"], "floor": "floor-1", "shape": shape,
                                "rooms": set(), "exits": set(zone.get("exits", [])),
                                "portals": set(), "assembly": set(zone.get("assembly", [])), "outdoor": True})
            for exit_data in W["exits"]:
                if exit_data.get("floor") != floor_id:
                    continue
                path = LineString([tuple(exit_data["position"]), tuple(exit_data["outdoor_entry"])]).buffer(0.6)
                shapes.append(path)
                records.append({"id": "connector:" + exit_data["id"], "floor": floor_id, "shape": path,
                                "rooms": set(exit_data.get("rooms", [])), "exits": {exit_data["id"]},
                                "portals": set(), "assembly": set()})

        # Put the stair landings into their floor walkable region so JuPedSim can reach them.
        for stair in W.get("stairs", []):
            portal = stair.get("portals", {}).get(floor_id)
            if portal:
                center = Point(portal["center"])
                shapes.append(center.buffer(0.5))
                records.append({"id": "landing:" + stair["id"] + ":" + floor_id,
                                "floor": floor_id, "shape": center.buffer(0.5), "rooms": set(),
                                "exits": set(), "portals": {stair["id"]}, "assembly": set()})

        merged = unary_union(shapes).buffer(0.03).buffer(-0.03).buffer(0)
        parts = [merged] if merged.geom_type == "Polygon" else [p for p in getattr(merged, "geoms", []) if p.geom_type == "Polygon"]
        parts = [p for p in parts if p.area >= 1.0]
        parts.sort(key=lambda p: -p.area)
        built = []
        for index, shape in enumerate(parts, 1):
            try:
                poly = clean(shape)
                if poly is None:
                    continue
                piece = Piece(f"{floor_id}-engine-{index:02d}", poly, floor["elevation"])
                piece.floor = floor_id; piece.source_component = piece.id; piece.geometry_part = index
                overlaps = [r for r in records if r["shape"].intersection(poly).area > 0.05]
                piece.room_ids = set().union(*(r["rooms"] for r in overlaps)) if overlaps else set()
                piece.exit_ids = set().union(*(r["exits"] for r in overlaps)) if overlaps else set()
                piece.portal_ids = set().union(*(r["portals"] for r in overlaps)) if overlaps else set()
                piece.assembly_ids = set().union(*(r["assembly"] for r in overlaps)) if overlaps else set()
                piece.assumed_connectors = sum(1 for r in overlaps if r.get("assumed"))
                piece.outdoor = any(r.get("outdoor") for r in overlaps)
                built.append(piece)
            except Exception:
                continue
        if not built:
            raise ValueError(f"could not build any JuPedSim walkable geometry for {floor_id}")
        source_shapes[floor_id] = built
        source_records[floor_id] = records

    pieces = [piece for floor_pieces in source_shapes.values() for piece in floor_pieces]
    pieces_by_id = {piece.id: piece for piece in pieces}
    rooms_by_id = {r["room"]: r for r in W["spawn_rooms"]}
    rooms_to_piece = {}
    spawn = []
    furniture_by_room = {}
    for item in furniture:
        if item.get("room"):
            furniture_by_room.setdefault(item["room"], []).append(item)
    review_doors = review.get("doors", {})
    entrance_by_room = {}
    for entry in entrances:
        door = review_doors.get(entry.get("door"), {})
        if door.get("type") not in ("ignore",):
            entrance_by_room.setdefault(entry.get("room"), []).append(entry)

    for room in W["spawn_rooms"]:
        room_poly = rings_polygon(room["polygon"]).buffer(0)
        candidates = [(room_poly.intersection(piece.poly).area, piece) for piece in source_shapes.get(room["floor"], [])]
        candidates = [(area, piece) for area, piece in candidates if area > 0.15]
        if not candidates:
            continue
        _, piece = max(candidates, key=lambda item: item[0])
        safe_room = room_poly.intersection(piece.poly).buffer(-0.05)
        if safe_room.is_empty or safe_room.area < 0.15:
            continue
        source = room_sources.get(room["room"], {})
        raw = source.get("walk_point", room_poly.representative_point().coords[0])
        point = Point(raw[:2])
        if not safe_room.covers(point):
            point = safe_room.representative_point()
        base = {"id": "room:" + room["room"], "x": point.x, "y": point.y, "kind": "room", "room": room["room"]}
        poi, seen = [base], {(round(point.x, 2), round(point.y, 2))}
        for item in furniture_by_room.get(room["room"], []):
            box = item.get("bbox") or []
            if len(box) < 2:
                continue
            (xmin, ymin), (xmax, ymax) = box[0][:2], box[1][:2]
            cx, cy = item.get("center", [(xmin + xmax) / 2, (ymin + ymax) / 2])[:2]
            candidates_xy = [(xmin - .35, cy), (xmax + .35, cy), (cx, ymin - .35), (cx, ymax + .35)]
            valid = [(x, y) for x, y in candidates_xy if safe_room.covers(Point(x, y)) and piece.poly.buffer(-.25).covers(Point(x, y))]
            if valid:
                x, y = min(valid, key=lambda xy: math.dist((cx, cy), xy)); key = (round(x, 2), round(y, 2))
                if key not in seen:
                    poi.append({"id": "furniture:" + item["id"], "x": x, "y": y, "kind": "furniture", "room": room["room"]}); seen.add(key)
        for entry in entrance_by_room.get(room["room"], []):
            x, y = entry["inside"][:2]
            if safe_room.covers(Point(x, y)):
                key = (round(x, 2), round(y, 2))
                if key not in seen:
                    poi.append({"id": "entrance:" + entry["id"], "x": x, "y": y, "kind": "entrance", "room": room["room"]}); seen.add(key)
        rooms_to_piece[room["room"]] = piece.id
        spawn.append({"room": room, "shape": safe_room, "piece": piece, "points": poi})

    # Attach recorded exits, stairs, and assembly points to their containing engine geometry.
    portal_nodes = {}
    for stair in W.get("stairs", []):
        for floor_id, portal in stair.get("portals", {}).items():
            point = Point(portal["center"])
            candidates = [(piece.poly.distance(point), piece) for piece in source_shapes.get(floor_id, [])]
            candidates = [(distance, piece) for distance, piece in candidates if distance <= 1.0]
            if candidates:
                _, piece = min(candidates, key=lambda item: item[0])
                portal_nodes[f"{stair['id']}|{floor_id}"] = {"stair": stair["id"], "piece": piece.id, "x": point.x, "y": point.y,
                    "z": piece.z, "floor": floor_id, "snapped": portal.get("snapped", False)}

    for exit_data in W["exits"]:
        if exit_data.get("floor") != "floor-1":
            continue
        point = Point(exit_data["position"])
        candidates = [(piece.poly.distance(point), piece) for piece in source_shapes["floor-1"]]
        candidates = [(distance, piece) for distance, piece in candidates if distance <= 2.0]
        if candidates:
            _, piece = min(candidates, key=lambda item: item[0]); piece.exit_ids.add(exit_data["id"])
    for ap in W.get("assembly_points", []):
        point = Point(ap["center"])
        candidates = [(piece.poly.distance(point), piece) for piece in source_shapes["floor-1"]]
        candidates = [(distance, piece) for distance, piece in candidates if distance <= 1.0]
        if candidates:
            _, piece = min(candidates, key=lambda item: item[0]); piece.assembly_ids.add(ap["id"])

    auto_links = [{"floor": link["floor"], "kind": link["kind"], "gap_m": link["gap_m"],
                   "from": link["from"], "to": link["to"], "rooms_joined": link.get("rooms_joined", [])}
                  for link in W.get("auto_links", [])]
    topology = {"floors": {f["id"]: f["elevation"] for f in W["floors"]},
                "pieces": {p.id: {"floor": p.floor, "z": p.z, "rooms": sorted(p.room_ids),
                                  "exits": sorted(p.exit_ids), "portals": sorted(p.portal_ids),
                                  "assembly_points": sorted(p.assembly_ids), "area_m2": round(p.poly.area, 2)} for p in pieces},
                "rooms_to_piece": rooms_to_piece, "portal_nodes": portal_nodes,
                "exits": W["exits"], "stairs": W.get("stairs", []), "assembly_points": W.get("assembly_points", []),
                "outdoor": W.get("outdoor", []), "assumed_connectors": auto_links,
                "scenario_links_used": 0, "assumed_links_excluded": len(auto_links), "floor_count": len(floors),
                "rooms_spawnable": len(spawn), "unreachable_room_ids": [], "unreachable_room_count": 0}
    return pieces, spawn, topology, []


def build_search_graph(pieces, topology, blocked_by_floor=None, router=None):
    router = router or AStarRouteAdapter()
    blocked_by_floor = blocked_by_floor or {}
    piece_map = {piece.id: piece for piece in pieces}
    nodes, edges = {}, []

    def add_node(node_id, piece_id, x, y, z, floor, kind, **extra):
        if piece_id not in piece_map:
            return
        point = (float(x), float(y), float(z))
        nodes[node_id] = {"id": node_id, "piece": piece_id, "point": point,
                          "floor": floor, "kind": kind, **extra}

    # Stairs create real transitions between distinct floor simulations.
    for portal in topology["portal_nodes"].values():
        stair_id, floor_id = portal["stair"], portal["floor"]
        add_node(f"stair:{stair_id}:{floor_id}", portal["piece"], portal["x"], portal["y"],
                 portal["z"], floor_id, "stair", stair=stair_id)

    exits = {e["id"]: e for e in topology["exits"]}
    for piece in pieces:
        for exit_id in piece.exit_ids:
            exit_data = exits.get(exit_id)
            if exit_data:
                x, y = exit_data["position"][:2]
                add_node(f"exit:{exit_id}", piece.id, x, y, piece.z, piece.floor,
                         "exit", exit=exit_id, assembly=exit_data.get("assembly"))

    for ap in topology["assembly_points"]:
        x, y = ap["center"][:2]
        candidates = [(piece.poly.distance(Point(x, y)), piece) for piece in pieces if "floor-1" == piece.floor]
        candidates = [(distance, piece) for distance, piece in candidates if distance <= 2.0]
        if candidates:
            _, piece = min(candidates, key=lambda item: item[0])
            piece.assembly_ids.add(ap["id"])
            add_node(f"safe:{ap['id']}", piece.id, x, y, piece.z, "outdoor", "safe",
                     assembly=ap["id"], label=ap.get("name", ap["id"]))

    adjacency = {node_id: [] for node_id in nodes}

    def connect(a, b, kind, weight=None, **metadata):
        if a not in nodes or b not in nodes:
            return
        pa, pb = nodes[a]["point"], nodes[b]["point"]
        length = float(weight if weight is not None else math.dist(pa, pb))
        edge_ab = {"from": a, "to": b, "kind": kind, "length_m": length, **metadata}
        edge_ba = {"from": b, "to": a, "kind": kind, "length_m": length,
                   "from_point": metadata.get("to_point", pb[:2]), "to_point": metadata.get("from_point", pa[:2]),
                   **{k: v for k, v in metadata.items() if k not in ("from_point", "to_point")}}
        if "from_point" not in edge_ab:
            edge_ab["from_point"] = pa[:2]; edge_ab["to_point"] = pb[:2]
        adjacency[a].append(edge_ab); adjacency[b].append(edge_ba)
        edges.append(edge_ab)

    # Search can move between stair/exits within the same JuPedSim walkable piece.
    by_piece = {}
    for node_id, node in nodes.items():
        if node["kind"] != "safe":
            by_piece.setdefault(node["piece"], []).append(node_id)
    for ids in by_piece.values():
        for i, a in enumerate(ids):
            for b in ids[i + 1:]:
                connect(a, b, "walk")

    # Keep assembly goals reachable only through their mapped street exit.
    for node_id, node in list(nodes.items()):
        if node["kind"] != "exit" or not node.get("assembly"):
            continue
        safe_id = f"safe:{node['assembly']}"
        if safe_id in nodes:
            connect(node_id, safe_id, "street_exit", 0.25, exit=node["exit"], assembly=node["assembly"])

    floor_order = list(topology["floors"])
    for stair in topology["stairs"]:
        stair_floors = [f for f in floor_order if f in stair.get("portals", {})]
        for lower, upper in zip(stair_floors, stair_floors[1:]):
            a, b = f"stair:{stair['id']}:{lower}", f"stair:{stair['id']}:{upper}"
            if a not in nodes or b not in nodes:
                continue
            pa, pb = nodes[a]["point"], nodes[b]["point"]
            rise = abs(pb[2] - pa[2])
            # The stored floor elevations determine vertical rise; no stair geometry is invented.
            connect(a, b, "stair", math.hypot(math.dist(pa[:2], pb[:2]), rise),
                    stair=stair["id"], stair_type=stair.get("type", "unknown"), vertical_m=rise,
                    from_point=pa[:2], to_point=pb[:2])

    return {"nodes": nodes, "adjacency": adjacency, "edges": edges, "router": router,
            "piece_map": piece_map, "blocked_by_floor": blocked_by_floor,
            "safe_nodes": sorted(node_id for node_id, node in nodes.items() if node["kind"] == "safe")}


def _edge_search_cost(edge, graph, fire):
    cost = edge["length_m"]
    if fire is None:
        return cost
    a = graph["nodes"][edge["from"]]["point"]
    b = graph["nodes"][edge["to"]]["point"]
    fx, fy = fire
    d = min(math.dist((fx, fy), a[:2]), math.dist((fx, fy), b[:2]))
    return cost + max(0.0, 8.0 - d) * 3.0


def search_evacuation_route(graph, start_piece, start_xy, algorithm, fire=None):
    safe_nodes = graph["safe_nodes"]
    if not safe_nodes:
        return None
    nodes = graph["nodes"]
    start_id = "__start__"
    adjacency = graph["adjacency"]
    start_edges = []
    for node_id, node in nodes.items():
        if node["piece"] != start_piece or node["kind"] == "safe":
            continue
        point = node["point"]
        piece = graph["piece_map"][start_piece]
        route = graph["router"].find_path(piece.poly, start_xy, point[:2], graph.get("blocked_by_floor", {}).get(node["floor"], ()))
        if not route["path"]: continue
        start_edges.append({"from": start_id, "to": node_id, "kind": "walk",
                            "length_m": route["distance_m"], "path_world": route["waypoints"],
                            "path_cells": route["path"], "nodes_explored": route["nodes_explored"],
                            "from_point": [start_xy[0], start_xy[1]], "to_point": point[:2]})
    if not start_edges:
        # A person already outside can route directly to any safe point in the current piece.
        for node_id in safe_nodes:
            node = nodes[node_id]
            if node["piece"] == start_piece:
                point = node["point"]
                piece = graph["piece_map"][start_piece]
                route = graph["router"].find_path(piece.poly, start_xy, point[:2], graph.get("blocked_by_floor", {}).get(node["floor"], ()))
                if route["path"]:
                    start_edges.append({"from": start_id, "to": node_id, "kind": "walk",
                        "length_m": route["distance_m"], "path_world": route["waypoints"], "path_cells": route["path"],
                        "nodes_explored": route["nodes_explored"], "from_point": [start_xy[0], start_xy[1]], "to_point": point[:2]})
    if not start_edges:
        return None

    safe_points = [nodes[node_id]["point"] for node_id in safe_nodes]

    def heuristic(node_id):
        if node_id == start_id:
            return min((math.dist((start_xy[0], start_xy[1], nodes[n["to"]]["point"][2]), nodes[n["to"]]["point"])
                        for n in start_edges), default=0.0)
        point = nodes[node_id]["point"]
        return min(math.dist(point, goal) for goal in safe_points)

    # Each frontier entry uses hop count for BFS, accumulated metres for Dijkstra,
    # accumulated metres plus geometric lower bound for A*, and only the lower bound for Greedy.
    frontier, came_from, route_cost = [], {start_id: None}, {start_id: 0.0}
    import heapq
    for edge in start_edges:
        target = edge["to"]
        route_cost[target] = edge["length_m"]
        came_from[target] = (start_id, edge)
        priority = 1.0 if algorithm == "BFS" else edge["length_m"]
        if algorithm == "A*": priority += heuristic(target)
        if algorithm == "Greedy": priority = heuristic(target)
        heapq.heappush(frontier, (priority, target))
    found = None
    while frontier:
        _, current = heapq.heappop(frontier)
        if nodes[current]["kind"] == "safe":
            found = current; break
        for edge in adjacency.get(current, []):
            nxt = edge["to"]
            if edge["kind"] == "walk" and "path_world" not in edge:
                from_node, to_node = nodes[current], nodes[nxt]
                piece = graph["piece_map"][from_node["piece"]]
                route = graph["router"].find_path(piece.poly, from_node["point"][:2], to_node["point"][:2],
                    graph.get("blocked_by_floor", {}).get(from_node["floor"], ()))
                if not route["path"]: continue
                edge.update({"length_m": route["distance_m"], "path_world": route["waypoints"],
                             "path_cells": route["path"], "nodes_explored": route["nodes_explored"]})
                reverse = next((e for e in adjacency.get(nxt, []) if e["to"] == current and e["kind"] == "walk"), None)
                if reverse:
                    reverse.update({"length_m": route["distance_m"], "path_world": list(reversed(route["waypoints"])),
                                    "path_cells": list(reversed(route["path"])), "nodes_explored": route["nodes_explored"]})
            weight = 1.0 if algorithm == "BFS" else _edge_search_cost(edge, graph, fire)
            candidate = route_cost[current] + weight
            if nxt in route_cost and candidate >= route_cost[nxt] - 1e-9:
                continue
            route_cost[nxt] = candidate; came_from[nxt] = (current, edge)
            if algorithm == "BFS": priority = candidate
            elif algorithm == "Dijkstra": priority = candidate
            elif algorithm == "A*": priority = candidate + heuristic(nxt)
            else: priority = heuristic(nxt)
            heapq.heappush(frontier, (priority, nxt))
    if found is None:
        return None

    path_nodes, path_edges = [found], []
    current = found
    while current != start_id:
        previous, edge = came_from[current]
        path_edges.append(edge); path_nodes.append(previous); current = previous
    path_nodes.reverse(); path_edges.reverse()
    waypoints = [{"x": float(start_xy[0]), "y": float(start_xy[1]),
                  "z": nodes[path_nodes[1]]["point"][2], "floor": nodes[path_nodes[1]]["floor"],
                  "kind": "start"}]
    for edge in path_edges:
        node = nodes[edge["to"]]; z, floor = node["point"][2], node["floor"]
        coords = edge.get("path_world")
        if coords:
            for i, (x, y) in enumerate(coords):
                final = i == len(coords) - 1
                point = {"x": float(x), "y": float(y), "z": z, "floor": floor,
                    "kind": node["kind"] if final else "walk",
                    "label": node.get("exit") or node.get("assembly") or node.get("stair") or node["id"] if final else None,
                    "piece": node["piece"]}
                if not waypoints or any(abs(point[k] - waypoints[-1][k]) > 0.01 for k in ("x", "y", "z")) or floor != waypoints[-1]["floor"]:
                    waypoints.append(point)
        else:
            x, y, _ = node["point"]
            waypoints.append({"x": x, "y": y, "z": z, "floor": floor, "kind": node["kind"],
                "label": node.get("exit") or node.get("assembly") or node.get("stair") or node["id"], "piece": node["piece"]})
    distance_m = sum(edge.get("length_m", 0.0) for edge in path_edges)
    path_cells = [{"floor": nodes[edge["to"]]["floor"], "cell": cell}
                  for edge in path_edges for cell in edge.get("path_cells", [])]
    nodes_explored = sum(edge.get("nodes_explored", 0) for edge in path_edges)
    transitions = [{"stair": edge.get("stair"), "from_floor": nodes[edge["from"]]["floor"],
                    "to_floor": nodes[edge["to"]]["floor"]} for edge in path_edges if edge.get("kind") == "stair"]
    selected_exit = next((nodes[node_id].get("exit") for node_id in path_nodes if nodes.get(node_id, {}).get("kind") == "exit"), None)
    selected_assembly = nodes[found].get("assembly")
    return {"algorithm": algorithm, "nodes": path_nodes[1:], "edges": path_edges,
            "waypoints": waypoints, "distance_m": round(distance_m, 2),
            "path_cells": path_cells, "nodes_explored": nodes_explored,
            "floor_transitions": transitions, "route_status": "routed",
            "exit": selected_exit, "assembly": selected_assembly}


def route_hazard_status(route, known_floors):
    """Report FDS coverage only when every indoor floor on a route has a hazard map."""
    floors = {point.get("floor") for point in (route or {}).get("waypoints", [])
              if point.get("floor") and point.get("floor") != "outdoor"}
    return "fds" if floors and floors.issubset(set(known_floors)) else "unknown"


def _route_crosses_new_block(person, blocked_xy, floor, cell_size=0.5):
    """Check only the active same-floor route remainder against new FDS cells."""
    if not blocked_xy:
        return False
    steps = person.get("evacuation_waypoints", [])
    start_index = person.get("evacuation_waypoint", 0)
    remaining = steps[start_index:]
    points = [(person["x"], person["y"], person.get("floor"))]
    points.extend((step["x"], step["y"], step.get("floor")) for step in remaining)
    radius = cell_size * math.sqrt(0.5) + 0.03
    radius_sq = radius * radius
    for left, right in zip(points, points[1:]):
        if left[2] != floor or right[2] != floor:
            continue
        dx, dy = right[0] - left[0], right[1] - left[1]
        length_sq = dx * dx + dy * dy
        for bx, by in blocked_xy:
            t = 0.0 if length_sq <= 1e-12 else max(0.0, min(1.0, ((bx-left[0])*dx + (by-left[1])*dy) / length_sq))
            if (bx - (left[0] + t * dx)) ** 2 + (by - (left[1] + t * dy)) ** 2 <= radius_sq:
                return True
    return False


def compare_evacuation_algorithms(people, graph, fire=None):
    names = ("BFS", "Dijkstra", "A*", "Greedy")
    result = {}
    for algorithm in names:
        paths = []
        for person in people:
            route = search_evacuation_route(graph, person["piece"].id, (person["x"], person["y"]), algorithm, fire)
            if route:
                paths.append({"idx": person["idx"], "floor": person["floor"], "start": [person["x"], person["y"]], **route})
        exits, assemblies = Counter(p["exit"] for p in paths), Counter(p["assembly"] for p in paths)
        lengths = [p["distance_m"] for p in paths]
        result[algorithm] = {"paths": paths, "summary": {"routed": len(paths), "unrouted": len(people) - len(paths),
            "mean_distance_m": round(sum(lengths) / len(lengths), 2) if lengths else 0,
            "min_distance_m": min(lengths) if lengths else 0, "max_distance_m": max(lengths) if lengths else 0,
            "by_exit": dict(exits), "by_assembly": dict(assemblies)}}
    return {"algorithms": result, "agent_count": len(people), "fire": fire}


def _inside_point(shape, rng, margin=0.3):
    safe = shape.buffer(-margin)
    if safe.is_empty:
        safe = shape
    parts = [part for part in _geometry_parts(safe) if part.area > 0.1]
    if not parts:
        return None
    part = rng.choices(parts, weights=[p.area for p in parts], k=1)[0]
    minx, miny, maxx, maxy = part.bounds
    for _ in range(60):
        point = Point(rng.uniform(minx, maxx), rng.uniform(miny, maxy))
        if part.contains(point):
            return point.x, point.y
    point = part.representative_point()
    return point.x, point.y


def read_runtime_commands(target):
    for line in sys.stdin:
        try:
            target.put(json.loads(line))
        except Exception:
            continue


def create_people(spawn, agents, rng, mode, poi_pools):
    people, taken = [], {}
    tries, max_tries = 0, max(agents * 60, 100)
    while len(people) < agents and tries < max_tries:
        tries += 1
        location = select_spawn_room(spawn, rng)
        if location is None:
            break
        piece = location["piece"]
        pos = _inside_point(location["shape"], rng)
        if pos is None or any(math.dist(pos, q) < 0.8 for q in taken.get(piece.id, [])):
            continue
        try:
            handle = piece.add(pos, pos, 0.0)
        except Exception:
            continue
        taken.setdefault(piece.id, []).append(pos)
        idx = len(people) + 1
        # Comfortable, visible indoor walking pace; keep below a brisk walk.
        speed = round(rng.uniform(0.95, 1.30), 2)
        piece_points = poi_pools.get(piece.id, location["points"])
        points = points_for_mode(piece_points, mode)
        people.append({"idx": idx, "name": f"P{idx:03d}", "floor": location["room"]["floor"], "z": piece.z,
                       "room": location["room"]["room"], "room_name": location["room"]["name"],
                       "x": round(pos[0], 2), "y": round(pos[1], 2), "piece": piece, "h": handle,
                       "speed": speed, "state": "idle", "activity": "idle", "until": rng.uniform(0.4, 2.0),
                       "deadline": 0.0, "goal": pos, "poi_id": None, "points": points,
                       "mode": mode, "last_progress_t": 0.0, "last_pos": pos, "stuck_reported": False})
    return people


def _simple_route_record(person, route_status=None):
    if route_status == "arrived" or person.get("state") == "safe":
        return {"person_id": f"sim:{person['idx']}", "idx": person["idx"], "exit_id": person.get("evacuation_exit"),
                "waypoints": [], "path_cells": [], "status": "arrived", "route_status": "arrived",
                "planned_at_sim_t": person.get("planned_at_sim_t", 0.0)}
    status = route_status or ("walking" if person.get("state") == "walking" else "no_route")
    if status == "no_route":
        return {"person_id": f"sim:{person['idx']}", "idx": person["idx"], "exit_id": None,
                "current_position": [round(person["x"], 3), round(person["y"], 3)],
                "waypoints": [], "path_cells": [], "status": "no_route", "route_status": "no_route",
                "reason": person.get("route_reason"), "planned_at_sim_t": person.get("planned_at_sim_t", 0.0)}
    steps = person.get("evacuation_waypoints", [])
    index = person.get("evacuation_waypoint", 0)
    route = person.get("evacuation_route", [])
    anchor = route[0] if index == 0 and route else (steps[index - 1] if index > 0 and steps else None)
    points = ([anchor] if anchor else []) + steps[index:]
    points = [dict(point) for i, point in enumerate(points)
              if i == 0 or math.dist((points[i-1]["x"], points[i-1]["y"]), (point["x"], point["y"])) > 0.04]
    route_cells = person.get("evacuation_path_cells", [])
    cell_index = person.get("evacuation_cell_index", 0)
    return {"person_id": f"sim:{person['idx']}", "idx": person["idx"],
            "exit_id": person.get("evacuation_exit"), "waypoints": points,
            "path_cells": route_cells[cell_index:], "distance_m": round(sum(
                math.dist((a["x"], a["y"]), (b["x"], b["y"])) for a, b in zip(points, points[1:])), 3),
            "status": "walking", "route_status": "walking",
            "planned_at_sim_t": person.get("planned_at_sim_t", 0.0)}


def _assign_simple_route(person, adapter, blocked_xy, sim_t, hazard_version):
    route = adapter.plan((person["x"], person["y"]), blocked_xy, allowed_polygon=person["piece"].poly)
    if route is None:
        person["piece"].speed(person["h"], 0.0)
        person["evacuating"] = True
        person["state"], person["activity"] = "stalled", "no_route"
        person["evacuation_route"], person["evacuation_waypoints"] = [], []
        person["evacuation_path_cells"], person["evacuation_cell_index"] = [], 0
        person["evacuation_exit"] = None
        person["route_reason"] = "no reachable unblocked exit from current grid cell"
        person["planned_at_sim_t"] = sim_t
        person["hazard_version"] = hazard_version
        return False
    points_xy = route["waypoints_xy"]
    from shapely.geometry import LineString
    if len(points_xy) > 1 and not person["piece"].poly.covers(LineString([(p["x"], p["y"]) for p in points_xy])):
        person["piece"].speed(person["h"], 0.0)
        person["evacuating"] = True
        person["state"], person["activity"] = "stalled", "no_route"
        person["evacuation_route"], person["evacuation_waypoints"] = [], []
        person["evacuation_path_cells"], person["evacuation_cell_index"] = [], 0
        person["evacuation_exit"] = None
        person["route_reason"] = "A* path leaves the person's JuPedSim walkable component"
        person["planned_at_sim_t"] = sim_t
        person["hazard_version"] = hazard_version
        return False
    waypoints = [{"x": float(p["x"]), "y": float(p["y"]), "z": person["z"],
                  "floor": "floor-1", "piece": person["piece"].id,
                  "kind": "start" if i == 0 else ("exit" if i == len(points_xy) - 1 else "walk")}
                 for i, p in enumerate(points_xy)]
    person["evacuation_route"] = waypoints
    person["evacuation_waypoints"] = waypoints[1:]
    person["evacuation_waypoint"] = 0
    person["evacuation_path_cells"] = route["path_cells"]
    person["evacuation_cell_index"] = 0
    person["evacuation_exit"] = route["exit_id"]
    person["route_reason"] = None
    person["route_distance_m"] = route["distance_m"]
    person["planned_at_sim_t"] = sim_t
    person["hazard_version"] = hazard_version
    person["evacuating"] = True
    if not person["evacuation_waypoints"]:
        person["state"], person["activity"] = "safe", "safe"
        return True
    step = person["evacuation_waypoints"][0]
    person["piece"].steer(person["h"], (step["x"], step["y"]))
    person["piece"].speed(person["h"], person["speed"])
    person["goal"] = (step["x"], step["y"])
    person["deadline"] = sim_t + max(60.0, math.dist((person["x"], person["y"]), person["goal"]) / person["speed"] * 5.0)
    person["state"], person["activity"] = "walking", "evacuating"
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--agents", type=int, default=30)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--speed", type=float, default=1.0, help="simulated seconds per real second")
    ap.add_argument("--mode", choices=("daily", "wander"), default="daily",
                    help="daily room/furniture/entrance POIs, or the legacy random-room wander mode")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--max-seconds", type=float, default=0)
    a = ap.parse_args()
    if a.speed <= 0 or a.agents < 1:
        fail("--speed must be positive and --agents must be at least 1")
    rng = random.Random(a.seed)
    if not (D / "walkable.json").exists():
        fail(f"{D / 'walkable.json'} missing: run python Backend/tools/build_walkable.py")
    try:
        if ENABLE_MULTIFLOOR_ROUTING:
            pieces, spawn, topology, skipped = build_building()
        else:
            pieces, spawn, topology, skipped = build_floor_one()
    except Exception as exc:  # noqa: BLE001
        fail(f"building data/topology error: {exc}")
    if not spawn:
        fail("building has no simulation rooms after excluding invalid geometry")
    poi_pools = poi_pool_by_piece(spawn)
    people = create_people(spawn, a.agents, rng, a.mode, poi_pools)
    if not people:
        fail("could not place any person on floor-1")
    route_adapter = AStarRouteAdapter(cell_size=0.5) if ENABLE_MULTIFLOOR_ROUTING else FloorOneRouteAdapter(D, 0.5)
    blocked_by_floor = {}
    search_graph = build_search_graph(pieces, topology, blocked_by_floor, route_adapter) if ENABLE_MULTIFLOOR_ROUTING else None
    piece_by_id = {piece.id: piece for piece in pieces}
    # Each disconnected walkable piece owns an independent JuPedSim instance.
    # Empty pieces and pieces containing only stationary people do not need a
    # physics step. Recompute the set each tick so evacuation transfers start
    # stepping their destination piece on the very next tick.
    active_pieces = []
    peak_active_pieces = 0

    out({"type": "hello", "engine": f"jupedsim {jps.__version__}", "python": sys.version.split()[0],
         "mode": a.mode, "tick": TICK, "dt": DT, "speed_factor": a.speed, "seed": a.seed, "requested": a.agents,
         "floor": "multi-floor" if ENABLE_MULTIFLOOR_ROUTING else "floor-1", "floors": list(topology.get("floors", {"floor-1": 0.0})), "pieces": len(pieces),
         "active_pieces": 0, "skipped": skipped[:10], "topology": topology,
         "people": [{**{k: v for k, v in q.items() if k not in ("piece", "h", "speed", "state", "activity", "until", "deadline", "goal", "poi_id", "points", "mode", "last_progress_t", "last_pos", "stuck_reported")}, "piece_id": q["piece"].id} for q in people]})

    ticks = max(1, int(round(TICK / DT)))
    t, tick_count = 0.0, 0
    started = time.perf_counter()
    first = {q["idx"]: (q["x"], q["y"]) for q in people}
    activity_frames, outside, stuck = Counter(), {}, {}
    runtime_commands = queue.Queue()
    threading.Thread(target=read_runtime_commands, args=(runtime_commands,), daemon=True).start()
    evacuation_started = False
    while True:
        while True:
            try:
                command = runtime_commands.get_nowait()
            except queue.Empty:
                break
            if command.get("type") == "hazard_update":
                floor = command.get("floor")
                cells = tuple(sorted((round(float(p[0]), 3), round(float(p[1]), 3)) for p in command.get("blocked_cells", [])))
                if not ENABLE_MULTIFLOOR_ROUTING:
                    if floor != "floor-1":
                        continue
                    previous_cells = blocked_by_floor.get("floor-1", ())
                    blocked_by_floor["floor-1"] = cells
                    changed = []
                    if evacuation_started:
                        blocked_grid = route_adapter._blocked_cells(cells)
                        for person in people:
                            if not person.get("evacuating"):
                                continue
                            if person.get("state") == "stalled":
                                record = _simple_route_record(person)
                                record["status"] = "no_route"
                                changed.append(record)
                                continue
                            if person.get("state") != "walking":
                                continue
                            route_cells = person.get("evacuation_path_cells", [])
                            current_cell = route_adapter.world_to_cell((person["x"], person["y"]))
                            old_index = person.get("evacuation_cell_index", 0)
                            choices = range(old_index, len(route_cells))
                            nearest_index = min(choices, key=lambda i: abs(route_cells[i][0]-current_cell[0]) + abs(route_cells[i][1]-current_cell[1]), default=old_index)
                            person["evacuation_cell_index"] = nearest_index
                            remaining = route_cells[nearest_index:]
                            if set(remaining).intersection(blocked_grid):
                                _assign_simple_route(person, route_adapter, cells, t, command.get("version"))
                                record = _simple_route_record(person)
                                record["status"] = "replanned" if record["route_status"] == "walking" else "no_route"
                            else:
                                record = _simple_route_record(person)
                                record["status"] = "kept_unchanged"
                            changed.append(record)
                    out({"type": "event", "event": "evacuation_routes_updated", "routes": changed,
                         "hazard_version": command.get("version"), "hazard_status": "fds"})
                    continue
                if floor and blocked_by_floor.get(floor) != cells:
                    previous_cells = set(blocked_by_floor.get(floor, ()))
                    current_cells = set(cells)
                    newly_blocked = current_cells - previous_cells
                    cleared_cells = previous_cells - current_cells
                    blocked_by_floor[floor] = cells
                    search_graph = build_search_graph(pieces, topology, blocked_by_floor, route_adapter)
                    changed = []
                    if evacuation_started:
                        for person in people:
                            if not person.get("evacuating") or person.get("state") == "safe": continue
                            affected = _route_crosses_new_block(person, newly_blocked, floor)
                            retry_stalled = person.get("state") == "stalled" and bool(cleared_cells)
                            if not affected and not retry_stalled:
                                route = {"waypoints": person.get("evacuation_route", [])}
                                hazard_status = route_hazard_status(route, blocked_by_floor)
                                person["route_version"] = command.get("version")
                                person["hazard_version"] = command.get("version")
                                changed.append({"person_id": f"sim:{person['idx']}", "idx": person["idx"],
                                    "current_position": [round(person["x"], 3), round(person["y"], 3)],
                                    "current_floor": person["floor"], "exit_id": person.get("evacuation_exit"),
                                    "waypoints": route["waypoints"], "distance_m": person.get("route_distance_m"),
                                    "route_version": command.get("version"), "hazard_version": command.get("version"),
                                    "hazard_status": hazard_status,
                                    "route_status": ("no_safe_route" if not route["waypoints"] else
                                        ("routed" if hazard_status == "fds" else "routed_hazard_unknown")),
                                    "updated_at": time.time(),
                                    "status": "no_safe_route" if not route["waypoints"] else "preserved_valid"})
                                continue
                            route = search_evacuation_route(search_graph, person["piece"].id,
                                (person["x"], person["y"]), "A*", None)
                            if not route or len(route["waypoints"]) < 2:
                                person["piece"].speed(person["h"], 0.0)
                                person["state"], person["activity"] = "stalled", "no_safe_route"
                                person["evacuation_route"], person["evacuation_waypoints"] = [], []
                                changed.append({"person_id": f"sim:{person['idx']}", "idx": person["idx"],
                                    "current_floor": person["floor"], "status": "no_safe_route", "waypoints": [],
                                    "hazard_status": "fds" if person["floor"] in blocked_by_floor else "unknown"})
                                continue
                            person["evacuation_waypoints"] = route["waypoints"][1:]
                            person["evacuation_route"] = route["waypoints"]
                            person["route_version"] = command.get("version")
                            person["hazard_version"] = command.get("version")
                            person["evacuation_waypoint"] = 0; person["evacuation_exit"] = route["exit"]
                            person["route_distance_m"] = route["distance_m"]
                            step = person["evacuation_waypoints"][0]
                            person["piece"].steer(person["h"], (step["x"], step["y"]))
                            person["piece"].speed(person["h"], person["speed"])
                            person["goal"] = (step["x"], step["y"]); person["state"], person["activity"] = "walking", "evacuating"
                            hazard_status = route_hazard_status(route, blocked_by_floor)
                            changed.append({"person_id": f"sim:{person['idx']}", "idx": person["idx"],
                                "current_position": [round(person["x"], 3), round(person["y"], 3)],
                                "current_floor": person["floor"], "exit_id": route["exit"], "waypoints": route["waypoints"],
                                "path_cells": route["path_cells"], "floor_transitions": route["floor_transitions"],
                                "nodes_explored": route["nodes_explored"], "distance_m": route["distance_m"],
                                "route_version": command.get("version"), "hazard_version": command.get("version"),
                                "hazard_status": hazard_status,
                                "route_status": "routed" if hazard_status == "fds" else "routed_hazard_unknown",
                                "updated_at": time.time(), "status": "replanned"})
                    event_hazard_status = "fds" if all(r.get("hazard_status") == "fds" for r in changed) else "partial"
                    out({"type": "event", "event": "evacuation_routes_updated", "routes": changed,
                         "hazard_version": command.get("version"), "hazard_status": event_hazard_status})
                continue
            if command.get("type") != "evacuate":
                continue
            if not ENABLE_MULTIFLOOR_ROUTING:
                cells = tuple(sorted((round(float(p[0]), 3), round(float(p[1]), 3)) for p in command.get("blocked_cells", [])))
                blocked_by_floor["floor-1"] = cells
                planned_at = t
                started_plan = time.perf_counter()
                records, assigned = [], 0
                for person in people:
                    if person["floor"] != "floor-1" or person.get("state") == "safe":
                        continue
                    if _assign_simple_route(person, route_adapter, cells, planned_at,
                                            command.get("hazard_version") or 1):
                        assigned += int(person["state"] == "walking")
                    records.append(_simple_route_record(person))
                planning_seconds = time.perf_counter() - started_plan
                evacuation_started = True
                out({"type": "event", "event": "evacuation_started", "assigned": assigned,
                     "unassigned": len(people) - assigned, "fire_xy": [command["x"], command["y"]],
                     "algorithm": "external A*", "planning_seconds": round(planning_seconds, 4),
                     "exits": route_adapter.exit_markers, "routes": records})
                continue
            floor = command.get("hazard_floor")
            if floor is not None:
                cells = tuple(sorted((round(float(p[0]), 3), round(float(p[1]), 3)) for p in command.get("blocked_cells", [])))
                if blocked_by_floor.get(floor) != cells:
                    blocked_by_floor[floor] = cells
                    search_graph = build_search_graph(pieces, topology, blocked_by_floor, route_adapter)
            assigned = 0
            route_records = []
            for person in people:
                if person.get("state") == "safe":
                    continue
                route = search_evacuation_route(search_graph, person["piece"].id,
                    (person["x"], person["y"]), command.get("algorithm", "A*"), None)
                if not route or len(route["waypoints"]) < 2:
                    person["evacuating"] = True
                    person["state"], person["activity"] = "stalled", "no_safe_route"
                    person["evacuation_route"], person["evacuation_waypoints"] = [], []
                    route_records.append({"person_id": f"sim:{person['idx']}", "idx": person["idx"],
                        "current_position": [round(person["x"], 3), round(person["y"], 3)],
                        "current_floor": person["floor"], "exit_id": None, "waypoints": [],
                        "route_status": "no_safe_route", "hazard_status": "fds" if person["floor"] in blocked_by_floor else "unknown",
                        "route_version": command.get("hazard_version") or 1, "updated_at": time.time(), "status": "no_safe_route"})
                    continue
                person["evacuation_waypoints"] = route["waypoints"][1:]
                person["evacuation_route"] = route["waypoints"]
                person["evacuation_waypoint"] = 0
                person["route_version"] = command.get("hazard_version") or 1
                person["hazard_version"] = command.get("hazard_version")
                person["evacuating"] = True
                person["evacuation_exit"] = route["exit"]
                person["assembly"] = route["assembly"]
                person["route_distance_m"] = route["distance_m"]
                try:
                    step = person["evacuation_waypoints"][0]
                    if step["piece"] != person["piece"].id or step["floor"] != person["floor"]:
                        continue
                    target = (step["x"], step["y"])
                    person["piece"].steer(person["h"], target)
                    person["piece"].speed(person["h"], person["speed"])
                    person["goal"] = target
                    person["deadline"] = t + max(60.0, math.dist((person["x"], person["y"]), target) / person["speed"] * 5.0)
                    person["state"] = "walking"; person["activity"] = "evacuating"
                    assigned += 1
                    hazard_status = route_hazard_status(route, blocked_by_floor)
                    route_records.append({"person_id": f"sim:{person['idx']}", "idx": person["idx"],
                        "current_position": [round(person["x"], 3), round(person["y"], 3)],
                        "current_floor": person["floor"], "exit_id": route["exit"],
                        "waypoints": route["waypoints"], "path_cells": route["path_cells"],
                        "floor_transitions": route["floor_transitions"], "nodes_explored": route["nodes_explored"],
                        "distance_m": route["distance_m"],
                        "route_status": route["route_status"] if hazard_status == "fds" else "routed_hazard_unknown",
                        "route_version": command.get("hazard_version") or 1,
                        "hazard_version": command.get("hazard_version"),
                        "hazard_status": hazard_status,
                        "updated_at": time.time(), "status": "assigned"})
                except Exception:
                    continue
            evacuation_started = True
            out({"type": "event", "event": "evacuation_started", "assigned": assigned,
                 "unassigned": len(people) - assigned, "fire_xy": [command["x"], command["y"]],
                 "algorithm": command.get("algorithm", "Dijkstra"), "routes": route_records})
        active_pieces = list({person["piece"] for person in people if person["state"] == "walking"})
        peak_active_pieces = max(peak_active_pieces, len(active_pieces))
        _p0 = time.perf_counter()
        for piece in active_pieces:
            piece.step(ticks)
        _p1 = time.perf_counter()
        t = round(t + TICK, 6)
        tick_count += 1
        frame = []
        completed_routes = []
        for person in people:
            piece, handle = person["piece"], person["h"]
            try:
                x, y, yaw = piece.read(handle)
            except Exception as exc:  # noqa: BLE001
                fail(f"JuPedSim lost person {person['idx']}: {exc}")
            moved = math.dist((x, y), person["last_pos"])
            person["x"], person["y"] = x, y
            if moved >= 0.04:
                person["last_progress_t"] = t
                person["last_pos"] = (x, y)
            if tick_count % 10 == 0 and not piece.cover.covers(Point(x, y)):   # leaving-the-floor check is only needed a few times a second
                outside.setdefault(str(person["idx"]), {"t": t, "x": round(x, 3), "y": round(y, 3), "piece": piece.id})

            if person.get("evacuating") and person["state"] not in ("safe", "stalled"):
                reached = math.dist((x, y), person["goal"]) < 0.75
                timed_out = t >= person["deadline"]
                if reached:
                    person["evacuation_waypoint"] += 1
                    steps = person["evacuation_waypoints"]
                    if person["evacuation_waypoint"] >= len(steps):
                        piece.speed(handle, 0.0)
                        person["state"], person["activity"] = "safe", "safe"
                        person["evacuated_t"] = t
                        completed_routes.append({"person_id": f"sim:{person['idx']}", "idx": person["idx"],
                            "current_position": [round(x, 3), round(y, 3)], "current_floor": person["floor"],
                            "exit_id": person.get("evacuation_exit"), "waypoints": [], "route_status": "completed",
                            "hazard_status": route_hazard_status({"waypoints": person.get("evacuation_route", [])}, blocked_by_floor),
                            "route_version": person.get("route_version"), "hazard_version": person.get("hazard_version"),
                            "updated_at": time.time(), "status": "completed"})
                    else:
                        step = steps[person["evacuation_waypoint"]]
                        next_piece = piece_by_id.get(step.get("piece"))
                        if next_piece is None:
                            piece.speed(handle, 0.0)
                            person["state"], person["activity"] = "stalled", "stalled"
                            person["route_reason"] = "waypoint references an unknown JuPedSim component"
                        else:
                            try:
                                # Door-to-outdoor links and stair portals are explicit
                                # graph transitions. Transfer only at their recorded node.
                                if next_piece.id != piece.id or step["floor"] != person["floor"]:
                                    point = Point(step["x"], step["y"])
                                    if not next_piece.cover.covers(point):
                                        point = nearest_points(next_piece.poly, point)[0]
                                    piece.remove(handle)
                                    person["piece"] = next_piece
                                    person["h"] = next_piece.add((point.x, point.y), (point.x, point.y), 0.0)
                                    person["floor"], person["z"] = step["floor"], next_piece.z
                                    person["x"], person["y"] = point.x, point.y
                                    piece, handle, x, y = next_piece, person["h"], point.x, point.y
                                target = (step["x"], step["y"])
                                if step["kind"] == "safe" and math.dist((x, y), target) < 1.0:
                                    piece.speed(handle, 0.0)
                                    person["evacuation_waypoint"] = len(steps)
                                    person["state"], person["activity"] = "safe", "safe"
                                    completed_routes.append({"person_id": f"sim:{person['idx']}", "idx": person["idx"],
                                        "current_position": [round(x, 3), round(y, 3)], "current_floor": person["floor"],
                                        "exit_id": person.get("evacuation_exit"), "waypoints": [], "route_status": "completed",
                                        "hazard_status": route_hazard_status({"waypoints": person.get("evacuation_route", [])}, blocked_by_floor),
                                        "route_version": person.get("route_version"), "hazard_version": person.get("hazard_version"),
                                        "updated_at": time.time(), "status": "completed"})
                                else:
                                    piece.steer(handle, target)
                                    piece.speed(handle, person["speed"])
                                    person["goal"] = target
                                    person["deadline"] = t + max(30.0, math.dist((x, y), target) / person["speed"] * 5.0)
                                    person["state"], person["activity"] = "walking", "evacuating"
                            except Exception as exc:
                                person["state"], person["activity"] = "stalled", "stalled"
                                person["route_reason"] = f"waypoint steering failed: {type(exc).__name__}: {exc}"
                elif timed_out:
                    piece.speed(handle, 0.0)
                    person["state"], person["activity"] = "stalled", "stalled"
                    person["route_reason"] = "JuPedSim waypoint timeout"
                else:
                    person["state"], person["activity"] = "walking", "evacuating"
            elif person["state"] == "idle" and t >= person["until"]:
                destination = select_destination(person["points"], person["poi_id"], rng)
                if destination is not None and math.dist((x, y), (destination["x"], destination["y"])) >= 0.4:
                    try:
                        piece.steer(handle, (destination["x"], destination["y"]))
                        piece.speed(handle, person["speed"])
                        person["goal"] = (destination["x"], destination["y"])
                        person["poi_id"] = destination["id"]
                        person["deadline"] = t + max(30.0, math.dist((x, y), person["goal"]) / person["speed"] * 4.0)
                        person["state"], person["activity"] = "walking", "walk"
                    except Exception:
                        person["until"] = t + 2.0
                else:
                    person["state"], person["activity"] = "standing", "dwell"
                    person["until"] = t + rng.uniform(8.0, 18.0)
            elif person["state"] == "walking":
                reached = math.dist((x, y), person["goal"]) < 0.7
                timed_out = t >= person["deadline"]
                if t - person["last_progress_t"] >= 8.0 and not reached:
                    stuck.setdefault(str(person["idx"]), {"t": t, "room": person["room"], "piece": piece.id})
                if reached or timed_out:
                    piece.speed(handle, 0.0)
                    person["state"], person["activity"] = "standing", "dwell"
                    person["until"] = t + rng.uniform(8.0, 18.0)
            elif person["state"] == "standing" and t >= person["until"]:
                person["state"], person["activity"] = "idle", "idle"
                person["until"] = t + rng.uniform(0.2, 1.0)

            activity_frames[person["activity"]] += 1
            state_code = 0 if person["state"] == "walking" else 1
            current_speed = person["speed"] if person["state"] == "walking" else 0.0
            if person.get("evacuating") and person["state"] == "walking" and person.get("evacuation_path_cells"):
                route_cells = person["evacuation_path_cells"]
                old_index = person.get("evacuation_cell_index", 0)
                current_cell = route_adapter.world_to_cell((x, y)) if not ENABLE_MULTIFLOOR_ROUTING else None
                if current_cell is not None:
                    person["evacuation_cell_index"] = min(
                        range(old_index, len(route_cells)),
                        key=lambda i: abs(route_cells[i][0]-current_cell[0]) + abs(route_cells[i][1]-current_cell[1]),
                        default=old_index)
            frame.append([person["idx"], round(x, 3), round(y, 3), round(yaw, 4), state_code,
                          person["activity"], person["state"], round(current_speed, 3), person["floor"], person["z"]])
        if completed_routes:
            out({"type": "event", "event": "evacuation_routes_updated", "routes": completed_routes,
                 "hazard_status": "partial" if any(r["hazard_status"] != "fds" for r in completed_routes) else "fds"})
        route_snapshot = None
        if evacuation_started and not ENABLE_MULTIFLOOR_ROUTING:
            route_snapshot = [_simple_route_record(person) for person in people
                              if person.get("evacuating") and person["state"] in ("walking", "stalled")]
        out({"type": "frame", "t": round(t, 2), "p": frame,
             **({"routes": route_snapshot} if route_snapshot is not None else {})})
        _p2 = time.perf_counter()
        _perf = globals().setdefault("_perf", [0.0, 0.0, 0])
        _perf[0] += _p1 - _p0; _perf[1] += _p2 - _p1; _perf[2] += 1
        if _perf[2] >= 50:
            sys.stderr.write(f"perf agents={len(people)} jupedsim_ms/tick={_perf[0] / _perf[2] * 1000:.1f} python_ms/tick={_perf[1] / _perf[2] * 1000:.1f} (tick budget at 1x = 100 ms)\n"); sys.stderr.flush()
            _perf[0] = _perf[1] = 0.0; _perf[2] = 0

        elapsed = time.perf_counter() - started
        if (a.selftest and t >= 3.0) or (a.max_seconds and t >= a.max_seconds):
            moved = []
            for person in people:
                x, y, _ = person["piece"].read(person["h"])
                moved.append(math.dist(first[person["idx"]], (x, y)))
            out({"type": "summary", "engine": jps.__version__, "python": sys.version.split()[0],
                 "mode": a.mode, "floor": "multi-floor" if ENABLE_MULTIFLOOR_ROUTING else "floor-1",
                 "floors": list(topology.get("floors", {"floor-1": 0.0})),
                 "simulated_seconds": round(t, 2), "ticks": tick_count,
                 "ticks_per_sim_second": round(tick_count / t, 2), "ticks_per_wall_second": round(tick_count / elapsed, 2),
                 "agents": len(people), "person_state_rows_expected": len(people) * tick_count,
                 "active_pieces": len(active_pieces), "peak_active_pieces": peak_active_pieces,
                 "total_pieces": len(pieces), "empty_pieces_not_stepped": len(pieces) - len(active_pieces),
                 "evacuated": sum(1 for q in people if q["state"] == "safe"),
                 "activity_frames": dict(activity_frames), "stuck": list(stuck.values()),
                 "outside_walkable": list(outside.values()), "unreachable_room_ids": topology.get("unreachable_room_ids", []),
                 "mean_displacement_m": round(sum(moved) / len(moved), 3), "max_displacement_m": round(max(moved), 3)})
            return
        target_wall_time = started + t / a.speed
        delay = target_wall_time - time.perf_counter()
        if delay > 0:
            time.sleep(delay)


if __name__ == "__main__":
    main()
