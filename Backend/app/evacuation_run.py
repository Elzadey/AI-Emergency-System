"""Create deterministic, replayable floor-one evacuation runs from AEGIS snapshots."""
from __future__ import annotations

import json
import math
import random
import sqlite3
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from .simple_route_adapter import FloorOneRouteAdapter


ASSEMBLY_ID = "AP-3"
DT = 0.1
EXIT_RATE_PER_M = 1.3
MAX_SIM_SECONDS = 180.0


def _read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _layers_at(frame, meta, tier):
    n = int(meta["nx"]) * int(meta["ny"])
    result = set()
    for layer in frame.get("h", [])[:2]:
        fields = {name: dict(values) for name, values in layer.items()}
        units = str(meta.get("units", {}).get("soot", ""))
        for i in range(n):
            temp = float(fields.get("temp", {}).get(i, 20.0))
            vis = float(fields.get("vis", {}).get(i, 30.0))
            soot = float(fields.get("soot", {}).get(i, 0.0))
            if "kg/m3" in units:
                soot *= 1_000_000
            if tier == 0:
                blocked = vis < 10.0 or temp > 80.0 or soot > 0.5
            elif tier == 1:
                blocked = vis < 3.0 or temp > 120.0
            else:
                # FDS output has no separate flame slice. The existing fire display
                # defines flame as gas temperature above 300 C; use that same field.
                blocked = temp > 300.0
            if blocked:
                result.add(i)
    return result


def _xy_cells(indices, meta):
    nx, origin, cell = int(meta["nx"]), meta["origin"], float(meta["cell_m"])
    return [[round(origin[0] + (i % nx + 0.5) * cell, 3),
             round(origin[1] + (i // nx + 0.5) * cell, 3)] for i in sorted(indices)]


def _frame_index(frames, t):
    idx = 0
    for i, frame in enumerate(frames):
        if float(frame["t"]) <= t + 1e-9:
            idx = i
        else:
            break
    return idx


def _dist(a, b):
    return math.hypot(float(a["x"]) - float(b["x"]), float(a["y"]) - float(b["y"]))


def _distance_to_polyline(person, points):
    best = math.inf
    for a, b in zip(points, points[1:]):
        dx, dy = b["x"] - a["x"], b["y"] - a["y"]
        den = dx * dx + dy * dy
        u = 0.0 if den <= 1e-12 else max(0.0, min(1.0, ((person["x"] - a["x"]) * dx + (person["y"] - a["y"]) * dy) / den))
        best = min(best, math.hypot(person["x"] - (a["x"] + u * dx), person["y"] - (a["y"] + u * dy)))
    return best if math.isfinite(best) else 0.0


def _route_for(adapter, start, hazard_frames, hazard_meta, frame_idx, start_t, min_tier=0):
    frame = hazard_frames[frame_idx]
    choices = []
    for tier in range(min_tier, 3):
        blocked_idx = _layers_at(frame, hazard_meta, tier)
        blocked_xy = _xy_cells(blocked_idx, hazard_meta)
        route = adapter.plan((start["x"], start["y"]), blocked_xy)
        if not route:
            continue
        exit_data = next((e for e in adapter.exits if e["id"] == route["exit_id"]), None)
        if not exit_data:
            continue
        outdoor = [round(float(v), 3) for v in exit_data["position"]]
        entrance = [round(float(v), 3) for v in exit_data["outdoor_entry"]]
        assembly = adapter.assembly_center
        points = [{"x": float(p["x"]), "y": float(p["y"]), "z": 0.0, "floor": "floor-1"}
                  for p in route["waypoints_xy"]]
        exit_index = len(points) - 1
        if math.dist((points[-1]["x"], points[-1]["y"]), entrance) > 0.08:
            points.append({"x": entrance[0], "y": entrance[1], "z": 0.0, "floor": "floor-1"})
        if math.dist((points[-1]["x"], points[-1]["y"]), assembly) > 0.08:
            points.append({"x": assembly[0], "y": assembly[1], "z": 0.0, "floor": "floor-1"})
        length = sum(_dist(a, b) for a, b in zip(points, points[1:]))
        choices.append({"exit_id": exit_data["id"], "waypoints": points,
                        "path_cells": route["path_cells"], "exit_index": exit_index,
                        "length_m": round(length, 3), "risk_tier": tier,
                        "risk_label": ("strict" if tier == 0 else "relaxed" if tier == 1 else "flame-only"),
                        "outdoor_entry": outdoor, "planned_at_sim_t": round(start_t, 1),
                        "nodes_explored": route["nodes_explored"]})
        # Prefer the strictest policy that finds any reachable route.
        break
    return min(choices, key=lambda r: (r["length_m"], r["exit_id"])) if choices else None


def _remaining_cells(adapter, person, route):
    cells = route.get("path_cells", [])
    if not cells:
        return set()
    here = adapter.world_to_cell((person["x"], person["y"]))
    nearest = min(range(len(cells)), key=lambda i: abs(cells[i][0] - here[0]) + abs(cells[i][1] - here[1]))
    return set(cells[nearest:])


def _advance(person, dt, sim_t):
    route = person.get("route")
    if not route or person["status"] != "walking":
        person["speed_now"] = 0.0
        return
    speed = person["speed"]
    budget = speed * dt
    points = route["waypoints"]
    i = person["waypoint_index"]
    if i > route["exit_index"] and sim_t < person["exit_release_t"]:
        person["speed_now"] = 0.0
        return
    while i < len(points) and budget > 1e-9:
        target = points[i]
        d = _dist(person, target)
        if d <= budget + 1e-8:
            person["x"], person["y"] = target["x"], target["y"]
            budget -= d
            i += 1
            if i > route["exit_index"] and sim_t < person["exit_release_t"]:
                budget = 0.0
        else:
            k = budget / max(d, 1e-9)
            person["x"] += (target["x"] - person["x"]) * k
            person["y"] += (target["y"] - person["y"]) * k
            budget = 0.0
    person["waypoint_index"] = i
    person["speed_now"] = speed if i < len(points) else 0.0
    if i >= len(points):
        person["x"], person["y"] = points[-1]["x"], points[-1]["y"]
        person["status"] = "arrived"
        person["arrived_at_sim_t"] = round(sim_t, 1)
        person["speed_now"] = 0.0


def generate_evacuation_run(snapshot: dict, db_path: Path, data_dir: Path, fds_run_path: Path,
                            runs_dir: Path, progress=None) -> dict:
    """Plan and kinematically replay an evacuation, then store it in existing AEGIS tables."""
    if snapshot.get("floor") not in (None, "floor-1"):
        raise ValueError("only a floor-1 evacuation snapshot is supported")
    floor_people = [dict(p) for p in snapshot.get("people", []) if p.get("floor") == "floor-1"]
    all_people = [dict(p) for p in snapshot.get("all_people", floor_people)]
    if not floor_people:
        raise ValueError("the snapshot has no people on floor 1")
    if len({p.get("id", p.get("idx")) for p in floor_people}) != len(floor_people):
        raise ValueError("the snapshot contains duplicate floor-1 person IDs")

    run_key = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:8]
    run_dir = Path(runs_dir) / run_key
    run_dir.mkdir(parents=True, exist_ok=False)
    fds = _read(Path(fds_run_path))
    frames, meta = fds["frames"], fds["meta"]
    fds_start_t = max(0.0, float(snapshot.get("hazard", {}).get("t", 0.0)))
    first_frame_idx = _frame_index(frames, fds_start_t)
    first_strict = _layers_at(frames[first_frame_idx], meta, 0)
    input_data = {
        "run_id": run_key,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "fire": snapshot.get("fire", {}),
        "people": [{"id": p.get("id", f"sim:{p.get('idx')}"), "idx": int(p["idx"]),
                    "x": float(p["x"]), "y": float(p["y"]), "floor": "floor-1"} for p in floor_people],
        "hazard": {"fds_run_id": snapshot.get("hazard", {}).get("fds_run_id"),
                   "t": fds_start_t, "blocked_cells": _xy_cells(first_strict, meta),
                   "policy": {"strict": "vis < 10 m OR T > 80 C OR soot > 0.5 mg/m3",
                              "relaxed": "vis < 3 m OR T > 120 C", "last_resort": "T > 300 C (FDS flame proxy)"}},
    }
    (run_dir / "evac_input.json").write_text(json.dumps(input_data, indent=2), encoding="utf-8")
    if progress:
        progress({"stage": "planning", "planned": 0, "total": len(floor_people)})

    adapter = FloorOneRouteAdapter(Path(data_dir), 0.5)
    walkable = _read(Path(data_dir) / "walkable.json")
    assembly = next((a for a in walkable.get("assembly_points", []) if a.get("id") == ASSEMBLY_ID and a.get("clear_path")), None)
    if not assembly:
        raise ValueError(f"no reviewed common safe assembly point {ASSEMBLY_ID}")
    allowed = set(assembly.get("exits", []))
    exits_by_id = {e["id"]: e for e in walkable.get("exits", [])}
    adapter.exits = [dict(e, outdoor_entry=exits_by_id[e["id"]]["outdoor_entry"])
                     for e in adapter.exits if e["id"] in allowed and e["id"] in exits_by_id]
    if not adapter.exits:
        raise ValueError(f"assembly point {ASSEMBLY_ID} has no reviewed floor-1 exit")
    adapter.assembly_center = tuple(map(float, assembly["center"]))
    adapter.exit_markers = [{"id": e["id"], "x": float(e["position"][0]), "y": float(e["position"][1]), "z": 0.0,
                            "floor": "floor-1"} for e in adapter.exits]

    rng = random.Random(41)
    routed, no_route, exit_queues = [], [], {}
    plan_by_idx = {}
    started_plan = time.perf_counter()
    for n, person in enumerate(sorted(floor_people, key=lambda p: int(p["idx"]))):
        route = _route_for(adapter, person, frames, meta, first_frame_idx, 0.0)
        if not route:
            record = {"person_id": person.get("id", f"sim:{person.get('idx')}"), "idx": int(person["idx"]),
                      "exit_id": None, "waypoints": [], "length_m": 0.0, "risk_tier": None, "status": "no_route",
                      "planned_at_sim_t": 0.0, "current_position": [float(person["x"]), float(person["y"])]}
            no_route.append(record); plan_by_idx[int(person["idx"])] = record
            person["route"] = None
            person["status"] = "no_route"
            person["speed"] = person["speed_now"] = 0.0
        else:
            exit_id = route["exit_id"]
            door = next(e for e in adapter.exits if e["id"] == exit_id)
            count = exit_queues.get(exit_id, 0); exit_queues[exit_id] = count + 1
            width = float(door.get("width_m") or door.get("width") or 1.0)
            route["queue_order"] = count
            route["queue_delay_s"] = round(count / max(0.3, EXIT_RATE_PER_M * width), 3)
            route["person_color"] = f"hsl({(int(person['idx']) * 137.508) % 360:.1f} 78% 46%)"
            person["speed"] = round(rng.uniform(1.1, 1.6), 3)
            person["speed_now"] = person["speed"]
            person["status"] = "walking"
            person["route"] = route
            person["waypoint_index"] = 1
            person["exit_release_t"] = route["queue_delay_s"]
            person["initial_route"] = json.loads(json.dumps(route))
            person["planned_at_sim_t"] = 0.0
            person["replans"] = 0
            routed.append(person); plan_by_idx[int(person["idx"])] = person
        if progress and (n + 1) % 10 == 0:
            progress({"stage": "planning", "planned": n + 1, "total": len(floor_people)})
    planning_seconds = time.perf_counter() - started_plan

    normalized_all = []
    by_idx = {int(p["idx"]): p for p in floor_people}
    for p in all_people:
        idx = int(p["idx"])
        base = by_idx.get(idx, p)
        normalized_all.append({"idx": idx, "name": p.get("name", f"P{idx:03d}"),
            "floor": p.get("floor", base.get("floor", "floor-1")), "room": p.get("room", base.get("room", "")),
            "room_name": p.get("room_name", base.get("room_name", "")), "character": p.get("character"),
            "x": float(base["x"]), "y": float(base["y"]), "z": float(base.get("z", 0.0)),
            "heading": float(base.get("heading", 0.0)), "speed": 0.0})
    normalized_all.sort(key=lambda p: p["idx"])

    cx = sqlite3.connect(str(db_path))
    cx.execute("PRAGMA journal_mode=WAL")
    cur = cx.execute("INSERT INTO sim_runs(started, agents, engine, seed) VALUES (?,?,?,?)",
                     (datetime.now(timezone.utc).isoformat(timespec="seconds"), len(normalized_all), "AEGIS kinematic evacuation", 41))
    db_run_id = int(cur.lastrowid)
    cx.executemany("INSERT INTO sim_people VALUES (?,?,?,?,?,?,?)",
        [(db_run_id, p["idx"], p["name"], p["floor"], p["room"], p["room_name"], p["character"]) for p in normalized_all])
    cx.executemany("INSERT OR REPLACE INTO person(run_id,person_id,character,profile,spawn_region) VALUES (?,?,?,?,?)",
        [(db_run_id, f"sim:{db_run_id}:{p['idx']}", p["character"],
          json.dumps({"mode": "evacuation", "speed_mps": plan_by_idx.get(p["idx"], {}).get("speed", 0)}, separators=(",", ":")), p["room"])
         for p in normalized_all])
    cx.commit()

    strict_hit_steps = bug_hit_steps = smoke_arrived_steps = 0
    following_distances = []
    first_violation = None
    arrivals = []
    previous_strict = set()
    started_sim = time.perf_counter()
    max_t = 0.0
    for step in range(int(MAX_SIM_SECONDS / DT) + 1):
        sim_t = round(step * DT, 1)
        frame_idx = _frame_index(frames, fds_start_t + sim_t)
        strict_raw = _layers_at(frames[frame_idx], meta, 0)
        strict_xy = _xy_cells(strict_raw, meta)
        strict_dilated = adapter._blocked_cells(strict_xy)
        if step and abs(sim_t - round(sim_t)) < 1e-8 and frame_idx != _frame_index(frames, fds_start_t + sim_t - DT):
            for person in routed:
                if person["status"] != "walking":
                    continue
                route = person["route"]
                tier_cells = _layers_at(frames[frame_idx], meta, route["risk_tier"])
                tier_xy = _xy_cells(tier_cells, meta)
                if _remaining_cells(adapter, person, route).intersection(adapter._blocked_cells(tier_xy)):
                    replanned = _route_for(adapter, person, frames, meta, frame_idx, sim_t)
                    person["replans"] += 1
                    person["planned_at_sim_t"] = sim_t
                    if replanned:
                        exit_id = replanned["exit_id"]
                        count = exit_queues.get(exit_id, 0); exit_queues[exit_id] = count + 1
                        replanned["queue_order"] = count
                        replanned["queue_delay_s"] = round(count / EXIT_RATE_PER_M, 3)
                        replanned["person_color"] = route["person_color"]
                        person["route"] = replanned
                        person["waypoint_index"] = 1
                        person["exit_release_t"] = sim_t + replanned["queue_delay_s"]
                    else:
                        person["status"] = "no_route"
                        person["route"] = None
        rows = []
        for p in normalized_all:
            live = by_idx.get(p["idx"])
            if live and live in routed and live["status"] == "walking" and step > 0:
                _advance(live, DT, sim_t)
                if live["status"] == "walking" and live.get("route"):
                    following_distances.append(_distance_to_polyline(live, live["route"]["waypoints"]))
                current_cell = adapter.world_to_cell((live["x"], live["y"]))
                if current_cell in strict_dilated:
                    strict_hit_steps += 1
                    was_blocked = current_cell in previous_strict
                    if was_blocked:
                        smoke_arrived_steps += 1
                    else:
                        bug_hit_steps += 1
                    if first_violation is None:
                        first_violation = {"t": sim_t, "idx": live["idx"], "x": round(live["x"], 3),
                                           "y": round(live["y"], 3), "cause": "smoke_arrived" if was_blocked else "bug"}
                if live["status"] == "arrived":
                    arrivals.append({"idx": live["idx"], "t": sim_t})
            if live:
                x, y = float(live["x"]), float(live["y"])
                status = live.get("status", "not_part_of_run")
                speed = float(live.get("speed_now", 0.0)) if status == "walking" else 0.0
                activity = "safe" if status == "arrived" else "evacuating" if status == "walking" else "no_route" if status == "no_route" else "not_part_of_run"
                heading = float(live.get("heading", 0.0))
                fl = live.get("floor", "floor-1")
            else:
                x, y, status, speed, activity, heading, fl = p["x"], p["y"], "not_part_of_run", 0.0, "not_part_of_run", p["heading"], p["floor"]
            pid = f"sim:{db_run_id}:{p['idx']}"
            rows.append((db_run_id, sim_t, pid, fl, x, y, heading, speed, "walking" if activity == "evacuating" else status, activity))
        cx.executemany("INSERT OR REPLACE INTO person_state(run_id,t,person_id,floor,x,y,heading,speed,state,activity) VALUES (?,?,?,?,?,?,?,?,?,?)", rows)
        cx.executemany("INSERT INTO sim_positions VALUES (?,?,?,?,?,?,?,?)",
            [(db_run_id, sim_t, r[2].rsplit(":", 1)[-1], r[4], r[5], next((p["z"] for p in normalized_all if p["idx"] == int(r[2].rsplit(":", 1)[-1])), 0.0), r[6], "walking" if r[9] == "evacuating" else r[8]) for r in rows])
        if step % 10 == 0:
            cx.commit()
            max_t = sim_t
            if progress:
                progress({"stage": "simulating", "sim_t": sim_t,
                          "arrived": sum(1 for p in routed if p["status"] == "arrived"), "total": len(routed)})
        previous_strict = strict_dilated
        if all(p["status"] in ("arrived", "no_route") for p in routed):
            max_t = sim_t
            break
    simulation_seconds = time.perf_counter() - started_sim
    cx.execute("UPDATE sim_runs SET ended=? WHERE id=?", (datetime.now(timezone.utc).isoformat(timespec="seconds"), db_run_id))
    cx.commit(); cx.close()

    final_routes = []
    for person in sorted(floor_people, key=lambda p: int(p["idx"])):
        live = plan_by_idx[int(person["idx"])]
        route = live.get("route") if int(person["idx"]) in by_idx else None
        if route:
            status = live.get("status", "walking")
            final_routes.append({"person_id": f"sim:{db_run_id}:{int(person['idx'])}", "idx": int(person["idx"]),
                "exit_id": route["exit_id"], "assembly_id": ASSEMBLY_ID, "waypoints": route["waypoints"],
                "length_m": route["length_m"], "risk_tier": route["risk_tier"], "risk_label": route["risk_label"],
                "status": status, "planned_at_sim_t": live.get("planned_at_sim_t", 0.0),
                "arrived_at_sim_t": live.get("arrived_at_sim_t"),
                "speed_mps": live.get("speed", 0.0), "replans": live.get("replans", 0),
                "person_color": route.get("person_color")})
        else:
            rec = plan_by_idx[int(person["idx"])]
            final_routes.append({**rec, "person_id": f"sim:{db_run_id}:{int(person['idx'])}",
                                 "assembly_id": ASSEMBLY_ID, "status": live.get("status", "no_route") if isinstance(live, dict) else "no_route"})
    lengths = [r["length_m"] for r in final_routes if r.get("length_m", 0) > 0]
    final_no_route = sum(r.get("status") == "no_route" for r in final_routes)
    arrived_times = [r["t"] for r in arrivals]
    checkpoints = []
    for checkpoint in range(10, int(math.ceil(max_t)) + 1, 10):
        checkpoints.append({"t": checkpoint, "at_assembly": sum(1 for t in arrived_times if t <= checkpoint)})
    if not checkpoints or checkpoints[-1]["t"] < max_t:
        checkpoints.append({"t": round(max_t, 1), "at_assembly": len(arrivals)})
    plan_data = {"run_id": run_key, "db_run_id": db_run_id, "floor": "floor-1", "dt": DT,
        "assembly": {"id": ASSEMBLY_ID, "name": assembly["name"], "x": assembly["center"][0], "y": assembly["center"][1]},
        "exits": adapter.exit_markers, "routes": final_routes,
        "summary": {"people": len(floor_people), "routed": len(routed), "no_route": final_no_route,
            "average_length_m": round(sum(lengths) / len(lengths), 3) if lengths else 0.0,
            "max_length_m": round(max(lengths), 3) if lengths else 0.0,
            "planning_seconds": round(planning_seconds, 4), "simulation_compute_seconds": round(simulation_seconds, 4),
            "simulated_seconds": max_t, "arrived": len(arrivals), "checkpoints": checkpoints,
            "strict_blocked_person_steps": strict_hit_steps, "bug_person_steps": bug_hit_steps,
            "smoke_arrived_person_steps": smoke_arrived_steps, "first_violation": first_violation,
            "following_distance_samples": len(following_distances),
            "following_distance_mean_m": round(sum(following_distances) / len(following_distances), 4) if following_distances else 0.0,
            "following_distance_max_m": round(max(following_distances), 4) if following_distances else 0.0}}
    (run_dir / "evac_plan.json").write_text(json.dumps(plan_data, indent=2), encoding="utf-8")
    return {"run_id": run_key, "db_run_id": db_run_id, "run_dir": str(run_dir),
            "plan": plan_data, "input": input_data}
