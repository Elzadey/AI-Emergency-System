"""Replay-time state reconstruction and camera selection for Phase 4 captures."""
from __future__ import annotations

import math
import sqlite3
from collections import Counter
from typing import Iterable


def _lerp(a: float | None, b: float | None, alpha: float) -> float | None:
    if a is None or b is None:
        return a if alpha < 0.5 else b
    return float(a) + (float(b) - float(a)) * alpha


def _heading_lerp(a: float | None, b: float | None, alpha: float) -> float | None:
    if a is None or b is None:
        return a if alpha < 0.5 else b
    delta = (float(b) - float(a) + math.pi) % (2 * math.pi) - math.pi
    return (float(a) + delta * alpha + math.pi) % (2 * math.pi) - math.pi


def person_states_at(
    connection: sqlite3.Connection, run_id: int, t: float, floor_elevations: dict[str, float] | None = None
) -> list[dict]:
    """Reconstruct a run snapshot at ``t`` using only bracketing stored rows.

    Exact timestamps return the stored row unchanged. Between samples, numeric
    values and wrapped heading are interpolated; categorical state/activity use
    the nearest endpoint. Rows outside the stored time range are never extrapolated.
    """
    if not math.isfinite(t):
        raise ValueError("simulation time must be finite")
    if not connection.execute("SELECT 1 FROM sim_runs WHERE id=?", (run_id,)).fetchone():
        raise ValueError(f"run_id {run_id} does not exist")
    people = connection.execute(
        "SELECT person_id FROM person WHERE run_id=? ORDER BY person_id", (run_id,)
    ).fetchall()
    result = []
    for (person_id,) in people:
        before = connection.execute(
            "SELECT t,floor,x,y,heading,speed,state,activity FROM person_state "
            "WHERE run_id=? AND person_id=? AND t<=? ORDER BY t DESC LIMIT 1",
            (run_id, person_id, t),
        ).fetchone()
        after = connection.execute(
            "SELECT t,floor,x,y,heading,speed,state,activity FROM person_state "
            "WHERE run_id=? AND person_id=? AND t>=? ORDER BY t LIMIT 1",
            (run_id, person_id, t),
        ).fetchone()
        if before is None or after is None:
            continue
        t0, t1 = float(before[0]), float(after[0])
        alpha = 0.0 if t1 == t0 else (t - t0) / (t1 - t0)
        nearest = before if alpha <= 0.5 else after
        floor = nearest[1]
        idx = int(person_id.rsplit(":", 1)[1]) if person_id.startswith(f"sim:{run_id}:") else None
        result.append({
            "run_id": run_id, "person_id": person_id, "idx": idx, "t": float(t),
            "floor": floor, "x": _lerp(before[2], after[2], alpha),
            "y": _lerp(before[3], after[3], alpha),
            "heading": _heading_lerp(before[4], after[4], alpha),
            "speed": _lerp(before[5], after[5], alpha),
            "state": nearest[6], "activity": nearest[7],
            "z": float((floor_elevations or {}).get(floor, 0.0)),
        })
    if not result:
        bounds = connection.execute(
            "SELECT MIN(t),MAX(t) FROM person_state WHERE run_id=?", (run_id,)
        ).fetchone()
        if bounds is None or bounds[0] is None:
            raise ValueError(f"run_id {run_id} has no stored person_state rows")
        raise ValueError(f"t={t} has no stored state bracket for run_id {run_id} (range {bounds[0]}..{bounds[1]})")
    return result


def person_in_camera(person: dict, camera: dict, aspect: float = 16 / 9, near: float = 0.1, far: float = 90.0) -> bool:
    """Test a building-coordinate person point against recorded camera pose/FOV."""
    px, py, pz = camera["pos"]
    tx, ty, tz = camera["target"]
    # Three.js world coordinates map the building's plan Y axis to negative Z.
    origin = (px, pz, -py)
    target = (tx, tz, -ty)
    point = (float(person["x"]), float(person.get("z", 0.0)), -float(person["y"]))
    forward = tuple(target[i] - origin[i] for i in range(3))
    flen = math.sqrt(sum(v * v for v in forward)) or 1.0
    forward = tuple(v / flen for v in forward)
    world_up = (0.0, 1.0, 0.0)
    right = (forward[2], 0.0, -forward[0])
    rlen = math.sqrt(sum(v * v for v in right)) or 1.0
    right = tuple(v / rlen for v in right)
    up = (right[1] * forward[2] - right[2] * forward[1],
          right[2] * forward[0] - right[0] * forward[2],
          right[0] * forward[1] - right[1] * forward[0])
    offset = tuple(point[i] - origin[i] for i in range(3))
    depth = sum(offset[i] * forward[i] for i in range(3))
    if depth <= near or depth >= far:
        return False
    tan_half = math.tan(math.radians(float(camera.get("fov", 70.0))) / 2)
    vertical = abs(sum(offset[i] * up[i] for i in range(3)))
    horizontal = abs(sum(offset[i] * right[i] for i in range(3)))
    return vertical <= depth * tan_half and horizontal <= depth * tan_half * aspect


def select_camera_subset(
    cameras: Iterable[dict], snapshots: dict[float, list[dict]], limit: int = 12,
    fixed_rooms: int = 3, fixed_corridors: int = 2, floor: str = "floor-1",
) -> list[dict]:
    """Choose populated floor cameras plus a deterministic room/corridor baseline."""
    cameras = [c for c in cameras if c.get("floor") == floor and c.get("kind") in ("room", "corridor")]
    scored = []
    for camera in cameras:
        best_count, best_t, total = 0, None, 0
        for t, states in snapshots.items():
            count = sum(1 for p in states if p.get("floor") == floor and person_in_camera(p, camera))
            total += count
            if count > best_count:
                best_count, best_t = count, t
        scored.append((camera, total, best_count, best_t))
    by_id = {c["id"]: c for c, *_ in scored}
    selected_ids: list[str] = []
    for kind, count in (("room", fixed_rooms), ("corridor", fixed_corridors)):
        fixed = sorted((c for c in cameras if c.get("kind") == kind), key=lambda c: c["id"])
        selected_ids.extend(c["id"] for c in fixed[:count])
    ranked = sorted(scored, key=lambda row: (-row[1], -row[2], row[0]["id"]))
    for camera, *_ in ranked:
        if len(selected_ids) >= limit:
            break
        if camera["id"] not in selected_ids and next((r[1] for r in scored if r[0]["id"] == camera["id"]), 0) > 0:
            selected_ids.append(camera["id"])
    for camera in sorted(cameras, key=lambda c: c["id"]):
        if len(selected_ids) >= limit:
            break
        if camera["id"] not in selected_ids:
            selected_ids.append(camera["id"])
    result = []
    for camera_id in selected_ids[:limit]:
        camera, total, best_count, best_t = next(row for row in scored if row[0]["id"] == camera_id)
        result.append({**camera, "sample_t": best_t if best_t is not None else next(iter(snapshots), None),
                       "candidate_count": best_count, "candidate_person_frames": total})
    return result


def frame_class_balance(visible_counts: Iterable[int]) -> dict[str, int]:
    counts = Counter("0" if n == 0 else "1" if n == 1 else "2+" for n in visible_counts)
    return {key: int(counts.get(key, 0)) for key in ("0", "1", "2+")}
