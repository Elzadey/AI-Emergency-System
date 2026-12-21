"""AEGIS evacuation run (floor 1).

Takes a snapshot of where every person stands, reads the FDS hazard frames, plans ONE route per person
(engine A*, avoiding smoke), walks everybody along their own route (exit -> outside -> assembly point)
with a kinematic simulation, and stores the result as a NEW run in the database so the normal
replay machinery can play it.

Hazard ladder (per person): strict -> relaxed -> flame-only.  "no_route" only if all three fail.
"""
from __future__ import annotations

import heapq
import json
import math
import time
from collections import deque
from pathlib import Path

import numpy as np

# ---------------------------------------------------------------- thresholds (documented in the report)
TIERS = ("strict", "relaxed", "flame")
LAYERS = (0, 1)               # FDS heights 0.5 m and 1.5 m
DT = 0.1                      # simulation step (s)
STORE_EVERY = 2               # store every 2nd step -> 5 Hz, like person_state
GATE_INTERVAL = 0.65          # s between two people through the same exit door
QUEUE_GAP = 0.45              # m between people waiting at a door
REPLAN_EVERY = 2.0            # s
LOOKAHEAD_M = 18.0            # replan only if smoke touches the next 18 m of the route


def _is_blocked(tier, temp, soot, vis):
    if tier == "strict":
        return (vis < 10.0) | (temp > 80.0) | (soot > 0.5)
    if tier == "relaxed":
        return (vis < 3.0) | (temp > 120.0)
    return temp > 300.0


class Hazard:
    """hazard_frames.json -> dense numpy arrays, blocked masks per time/tier."""

    def __init__(self, data: dict):
        m = data["meta"]
        self.ox, self.oy = m["origin"]; self.cell = m["cell_m"]; self.nx, self.ny = m["nx"], m["ny"]
        n = self.nx * self.ny
        self.times = [f["t"] for f in data["frames"]]
        self.temp = np.full((len(self.times), len(LAYERS), n), 20.0, dtype=np.float32)
        self.soot = np.zeros((len(self.times), len(LAYERS), n), dtype=np.float32)
        self.vis = np.full((len(self.times), len(LAYERS), n), 30.0, dtype=np.float32)
        for fi, f in enumerate(data["frames"]):
            for li, layer in enumerate(LAYERS):
                h = f["h"][layer]
                for key, arr in (("temp", self.temp), ("soot", self.soot), ("vis", self.vis)):
                    for idx, val in h.get(key, ()):
                        arr[fi, li, idx] = val
        self.meta = m
        self._masks = {}

    def frame_index(self, t):
        if t <= self.times[0]:
            return 0
        if t >= self.times[-1]:
            return len(self.times) - 1
        return int(np.searchsorted(self.times, t, side="right") - 1)

    def mask(self, fi, tier):
        key = (fi, tier)
        if key not in self._masks:
            b = np.zeros(self.nx * self.ny, dtype=bool)
            for li in range(len(LAYERS)):
                b |= _is_blocked(tier, self.temp[fi, li], self.soot[fi, li], self.vis[fi, li])
            self._masks[key] = b
        return self._masks[key]

    def blocked_world_cells(self, fi, tier):
        """list of (x, y) centres of blocked hazard cells."""
        idx = np.nonzero(self.mask(fi, tier))[0]
        rows, cols = idx // self.nx, idx % self.nx
        return [(self.ox + (c + 0.5) * self.cell, self.oy + (r + 0.5) * self.cell) for r, c in zip(rows, cols)]

    def stats(self, fi):
        return {tier: int(self.mask(fi, tier).sum()) for tier in TIERS}


# ---------------------------------------------------------------- geometry helpers
def _seg_len(pts):
    return [math.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1)]


class Walker:
    """one person walking along a polyline"""

    def __init__(self, idx, x, y, floor, z):
        self.idx, self.x, self.y, self.floor, self.z = idx, x, y, floor, z
        self.path = []          # [(x,y)]
        self.cum = [0.0]        # cumulative length
        self.s = 0.0
        self.gate_s = None      # arclength of the exit door
        self.exit_id = None
        self.assembly = None
        self.state = "still"    # still | moving | queue | safe
        self.risk = "clear"
        self.tier = None
        self.v = 1.3
        self.offset = 0.0
        self.yaw = 0.0
        self.passed_gate = False
        self.route_len = 0.0
        self.replans = 0
        self.walked = 0.0
        self.tried = 0
        self.target = None
        self.started_in_smoke = False

    def set_path(self, pts, gate_pt, gate_idx=None):
        self.path = [tuple(p) for p in pts]
        self.cum = [0.0]
        for a, b in zip(self.path, self.path[1:]):
            self.cum.append(self.cum[-1] + math.dist(a, b))
        self.s = 0.0
        self.route_len = self.cum[-1]
        # gate position = the path point equal to gate_pt (the exit door)
        self.gate_s = None
        for i, p in enumerate(self.path):
            if math.dist(p, gate_pt) < 1e-6:
                self.gate_s = self.cum[i]
                break
        self.passed_gate = False

    def point_at(self, s):
        s = max(0.0, min(s, self.cum[-1]))
        lo, hi = 0, len(self.cum) - 1
        while lo < hi - 1:
            mid = (lo + hi) // 2
            if self.cum[mid] <= s:
                lo = mid
            else:
                hi = mid
        seg = self.cum[hi] - self.cum[lo]
        f = 0.0 if seg < 1e-9 else (s - self.cum[lo]) / seg
        a, b = self.path[lo], self.path[hi]
        x, y = a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f
        dx, dy = b[0] - a[0], b[1] - a[1]
        n = math.hypot(dx, dy)
        return x, y, (dx / n if n > 1e-9 else 0.0), (dy / n if n > 1e-9 else 0.0)

    def remaining(self):
        """remaining polyline from the current position"""
        x, y, _, _ = self.point_at(self.s)
        out = [(x, y)]
        for i, p in enumerate(self.path):
            if self.cum[i] > self.s + 1e-6:
                out.append(p)
        return out


# ---------------------------------------------------------------- planner
class Planner:
    def __init__(self, adapter, walkable: dict, hazard: Hazard):
        self.a = adapter
        self.hz = hazard
        self.exit_info = {}
        aps = {ap["id"]: ap for ap in walkable.get("assembly_points", [])}
        for e in walkable.get("exits", []):
            if e.get("floor") == "floor-1":
                self.exit_info[e["id"]] = e
        self.aps = aps
        self.ap_count = {}
        self.exit_load = {e["id"]: 0 for e in adapter.exits}
        self._field_cache = {}
        self._blocked_cache = {}
        self.astar_calls = 0
        self.astar_ms = 0.0

    # blocked cell set (adapter cells) for a time frame and tier
    def blocked(self, fi, tier):
        key = (fi, tier)
        if key not in self._blocked_cache:
            cells = set()
            for xy in self.hz.blocked_world_cells(fi, tier):
                c = self.a.world_to_cell(xy)
                if 0 <= c[0] < self.a.width and 0 <= c[1] < self.a.height:
                    cells.add(c)
            self._blocked_cache[key] = frozenset(cells)
        return self._blocked_cache[key]

    def _bfs(self, grid, blocked, sources):
        """unit-cost distance (cells) from the source cells over the walkable edges"""
        dist = {}
        dq = deque()
        for s in sources:
            if s not in blocked:
                dist[s] = 0
                dq.append(s)
        edges = grid.edges
        while dq:
            c = dq.popleft()
            d = dist[c] + 1
            for nb in edges.get(c, ()):
                if nb not in dist and nb not in blocked:
                    dist[nb] = d
                    dq.append(nb)
        return dist

    def exit_fields(self, fi, tier):
        key = (fi, tier)
        if key not in self._field_cache:
            blocked = self.blocked(fi, tier)
            grid = self.a._grid(blocked)
            self._field_cache[key] = {e["id"]: self._bfs(grid, blocked, [e["cell"]]) for e in self.a.exits}
            if len(self._field_cache) > 12:
                self._field_cache.pop(next(iter(self._field_cache)))
        return self._field_cache[key]

    def _spread_point(self, ap_id):
        ap = self.aps[ap_id]
        k = self.ap_count.get(ap_id, 0)
        self.ap_count[ap_id] = k + 1
        r = min(ap.get("radius", 4.0) - 0.6, 0.7 + 0.55 * math.sqrt(k))
        ang = k * 2.399963
        return (ap["center"][0] + r * math.cos(ang), ap["center"][1] + r * math.sin(ang))

    def plan(self, w: Walker, t_hazard: float, first=False):
        """returns True if a route was set. Tries strict -> relaxed -> flame."""
        fi = self.hz.frame_index(t_hazard)
        start_cell = self.a.world_to_cell((w.x, w.y))
        for tier in TIERS:
            blocked = self.blocked(fi, tier)
            own = blocked
            if start_cell in blocked:
                # a person standing in smoke must be able to step out of it: open a 1.5 m disc around them
                own = frozenset(c for c in blocked if max(abs(c[0] - start_cell[0]), abs(c[1] - start_cell[1])) > 3)
            grid = self.a._grid(own)
            if not grid.is_walkable(*start_cell):
                nearest = self.a.nearest_walkable(start_cell, self.a.base_cells, max_radius=3)
                if nearest is None:
                    continue
                start_cell = nearest
            if own is blocked:
                fields = self.exit_fields(fi, tier)
                cand = [(fields[eid].get(start_cell), eid) for eid in fields if start_cell in fields[eid]]
            else:
                dist = self._bfs(grid, own, [start_cell])
                cand = [(dist.get(e["cell"]), e["id"]) for e in self.a.exits if e["cell"] in dist]
            cand = [(d, eid) for d, eid in cand if d is not None]
            if not cand:
                continue
            # nearest exit, but a busy door costs extra (half a metre per person already sent there)
            cell_m = self.a.cell_size
            cand.sort(key=lambda it: it[0] * cell_m + 0.5 * self.exit_load.get(it[1], 0))
            eid = cand[0][1]
            ex = next(e for e in self.a.exits if e["id"] == eid)
            t0 = time.perf_counter()
            path, explored = self.a.astar.find_path(grid, start_cell, ex["cell"])
            self.astar_ms += (time.perf_counter() - t0) * 1000
            self.astar_calls += 1
            if not path:
                continue
            pts = [self.a.cell_center(c) for c in path]
            pts[-1] = self.a.cell_center(ex["cell"])
            pts = self.a._smooth(pts, grid, own)
            pts[0] = (w.x, w.y)
            info = self.exit_info[eid]
            gate = tuple(ex["position"])
            outside = tuple(info["outdoor_entry"][:2])
            ap_id = info["assembly"]
            target = self._spread_point(ap_id) if first or w.assembly != ap_id else w.target
            full = pts[:-1] + [gate, outside, target]
            # drop the engine's last cell centre (we go straight to the real door point)
            w.set_path(full, gate)
            w.exit_id, w.assembly, w.target, w.tier = eid, ap_id, target, tier
            w.risk = {"strict": "clear", "relaxed": "smoke", "flame": "severe"}[tier]
            if first and w.risk == "clear" and start_cell in blocked:
                w.risk = "smoke"
                w.started_in_smoke = True
            if first:
                self.exit_load[eid] = self.exit_load.get(eid, 0) + 1
            return True
        return False

    def path_hits_smoke(self, w: Walker, fi, tier):
        blocked = self.blocked(fi, tier)
        if not blocked or w.passed_gate or w.gate_s is None:
            return False
        end = min(w.gate_s, w.s + LOOKAHEAD_M)
        s = w.s
        while s <= end:
            x, y, _, _ = w.point_at(s)
            if self.a.world_to_cell((x, y)) in blocked:
                return True
            s += 0.25
        return False


# ---------------------------------------------------------------- simulation
def run_evacuation(adapter, walkable, hazard_data, people, fire_elapsed_s=0.0, max_t=240.0, seed=7, progress=None):
    """people: [{idx,x,y,floor,z}]  ->  result dict with frames, plans, stats"""
    import random
    rnd = random.Random(seed)
    hz = Hazard(hazard_data)
    planner = Planner(adapter, walkable, hz)
    walkers = []
    t_plan0 = time.perf_counter()
    for p in people:
        w = Walker(int(p["idx"]), float(p["x"]), float(p["y"]), p.get("floor", "floor-1"), float(p.get("z", 0.0) or 0.0))
        w.v = round(rnd.uniform(1.1, 1.6), 2)
        w.offset = round(rnd.uniform(-0.18, 0.18), 3)
        walkers.append(w)
    on_floor1 = [w for w in walkers if w.floor == "floor-1"]
    # plan nearest-first so the door load balancing is stable
    order = sorted(on_floor1, key=lambda w: (w.x, w.y))
    no_route = []
    for i, w in enumerate(order):
        ok = planner.plan(w, fire_elapsed_s, first=True)
        if ok:
            w.state = "moving"
        else:
            w.state = "still"; w.risk = "no_route"; no_route.append(w.idx)
        if progress and i % 10 == 0:
            progress(i + 1, len(order))
    plan_seconds = time.perf_counter() - t_plan0

    gate_next = {}
    frames, step = [], 0
    t = 0.0
    violations = []          # steps where a moving person stood in a strict-blocked cell
    violations_flame = 0
    max_dev = 0.0
    replans = 0
    safe_curve = []
    last_safe = -1
    while t <= max_t + 1e-9:
        thaz = fire_elapsed_s + t
        fi = hz.frame_index(thaz)
        # ---- replan people whose next metres touch smoke
        if step % int(REPLAN_EVERY / DT) == 0 and step > 0:
            for w in on_floor1:
                if w.state in ("moving", "queue") and not w.passed_gate and planner.path_hits_smoke(w, fi, w.tier or "strict"):
                    keep = (w.path, w.cum, w.s, w.gate_s, w.tier, w.risk, w.exit_id, w.assembly, w.target)
                    snap = (w.x, w.y)
                    w.x, w.y, _, _ = w.point_at(w.s)
                    if planner.plan(w, thaz):
                        w.replans += 1; replans += 1
                    else:
                        w.path, w.cum, w.s, w.gate_s, w.tier, w.risk, w.exit_id, w.assembly, w.target = keep
                        w.x, w.y = snap
        # ---- queues at doors
        by_exit = {}
        for w in on_floor1:
            if w.state in ("moving", "queue") and not w.passed_gate and w.gate_s is not None:
                by_exit.setdefault(w.exit_id, []).append(w)
        limit = {}
        for eid, ws in by_exit.items():
            ws.sort(key=lambda w: w.gate_s - w.s)
            ahead = None
            for w in ws:
                if w.gate_s - w.s > 4.0:
                    break
                if ahead is None:
                    limit[w.idx] = (w.gate_s + 1e9) if t >= gate_next.get(eid, 0.0) else w.gate_s
                else:
                    limit[w.idx] = min(w.gate_s, ahead.s - QUEUE_GAP)
                ahead = w
        # ---- move
        for w in on_floor1:
            if w.state not in ("moving", "queue"):
                continue
            lim = limit.get(w.idx, float("inf"))
            new_s = max(w.s, min(w.s + w.v * DT, lim, w.cum[-1]))
            w.state = "queue" if (w.idx in limit and new_s <= w.s + 1e-9 and not w.passed_gate) else "moving"
            if w.gate_s is not None and not w.passed_gate and new_s > w.gate_s - 1e-6 and lim > w.gate_s:
                w.passed_gate = True
                gate_next[w.exit_id] = t + GATE_INTERVAL
            w.walked += max(0.0, new_s - w.s)
            w.s = new_s
            x, y, ux, uy = w.point_at(w.s)
            # sideways offset, fading to zero near the door
            fade = 1.0
            if w.gate_s is not None and not w.passed_gate:
                fade = max(0.0, min(1.0, (w.gate_s - w.s - 1.0) / 3.0))
            elif w.passed_gate:
                fade = 1.0
            ox, oy = -uy * w.offset * fade, ux * w.offset * fade
            max_dev = max(max_dev, abs(w.offset * fade))
            w.x, w.y = x + ox, y + oy
            if ux or uy:
                w.yaw = math.atan2(uy, ux)
            if w.s >= w.cum[-1] - 1e-6:
                w.state = "safe"
            # smoke check for the honest report
            c = adapter.world_to_cell((w.x, w.y))
            if not w.passed_gate:
                if c in planner.blocked(fi, "strict"):
                    violations.append((round(t, 1), w.idx, round(w.x, 2), round(w.y, 2)))
                if c in planner.blocked(fi, "flame"):
                    violations_flame += 1
        # ---- store frame
        if step % STORE_EVERY == 0:
            row = []
            for w in walkers:
                if w.state == "moving":
                    st, act, spd = "walking", "evacuating", w.v
                elif w.state == "queue":
                    st, act, spd = "idle", "evacuating", 0.0
                elif w.state == "safe":
                    st, act, spd = "idle", "safe", 0.0
                else:
                    st, act, spd = "idle", "idle", 0.0
                row.append((w.idx, round(w.x, 3), round(w.y, 3), round(w.yaw, 3), st, act, round(spd, 2), w.floor, w.z))
            frames.append((round(t, 2), row))
        n_safe = sum(1 for w in on_floor1 if w.state == "safe")
        if step % int(1 / DT) == 0:
            safe_curve.append((round(t), n_safe))
        if n_safe == len([w for w in on_floor1 if w.risk != "no_route"]) and t > 1.0:
            # hold two more seconds so the replay ends cleanly
            for _ in range(int(2 / DT)):
                step += 1; t += DT
                if step % STORE_EVERY == 0:
                    frames.append((round(t, 2), frames[-1][1]))
            break
        t += DT
        step += 1
    evac_done = all(w.state == "safe" for w in on_floor1 if w.risk != "no_route")
    plans = []
    for w in walkers:
        plans.append({"idx": w.idx, "floor": w.floor, "exit_id": w.exit_id, "assembly": w.assembly, "risk": w.risk,
                      "tier": w.tier, "length_m": round(w.route_len, 2), "walked_m": round(w.walked, 2), "speed": w.v,
                      "replans": w.replans, "waypoints": [{"x": round(p[0], 3), "y": round(p[1], 3)} for p in w.path],
                      "state_end": w.state})
    lens = [p["length_m"] for p in plans if p["exit_id"]]
    by_exit = {}
    for p in plans:
        if p["exit_id"]:
            by_exit[p["exit_id"]] = by_exit.get(p["exit_id"], 0) + 1
    stats = {
        "people": len(walkers), "on_floor_1": len(on_floor1), "routed": len(lens), "no_route": len(no_route),
        "no_route_idx": no_route, "avg_route_m": round(sum(lens) / len(lens), 2) if lens else 0.0,
        "max_route_m": round(max(lens), 2) if lens else 0.0, "plan_seconds": round(plan_seconds, 2),
        "astar_calls": planner.astar_calls, "astar_avg_ms": round(planner.astar_ms / max(1, planner.astar_calls), 1),
        "replans": replans, "people_per_exit": by_exit,
        "risk": {r: sum(1 for p in plans if p["risk"] == r) for r in ("clear", "smoke", "severe", "no_route")},
        "all_safe": evac_done, "t_all_safe_s": round(t, 1) if evac_done else None,
        "safe_curve": safe_curve[::5],
        "people_started_in_smoke": sum(1 for w in walkers if w.started_in_smoke),
        "people_touched_strict_smoke": len({v[1] for v in violations}),
        "people_touched_smoke_not_started_in_it": len({v[1] for v in violations} - {w.idx for w in walkers if w.started_in_smoke}),
        "steps_in_strict_smoke": len(violations), "first_strict_smoke_step": violations[0] if violations else None,
        "steps_in_flame_cells": violations_flame,
        "max_sideways_m": round(max_dev, 2), "fire_elapsed_at_start_s": fire_elapsed_s,
        "hazard_cells_strict_at_start": hz.stats(hz.frame_index(fire_elapsed_s)),
    }
    return {"frames": frames, "plans": plans, "stats": stats}


# ---------------------------------------------------------------- store as a replayable run
def store_run(conn, source_run_id, result, fire, extra_input):
    """creates sim_runs / sim_people / person / person_state / sim_positions rows for the evacuation; returns run id"""
    from datetime import datetime, timezone
    frames = result["frames"]
    src = []
    if source_run_id:
        src = conn.execute("SELECT idx,name,floor,room,room_name,character FROM sim_people WHERE run_id=? ORDER BY idx", (source_run_id,)).fetchall()
    meta = {r[0]: r for r in src}
    idxs = sorted({row[0] for _, rows in frames[:1] for row in rows})
    cur = conn.execute("INSERT INTO sim_runs(started, agents, engine, seed) VALUES (?,?,?,?)",
                       (datetime.now(timezone.utc).isoformat(timespec="seconds"), len(idxs), "AEGIS evacuation (kinematic)", 7))
    rid = cur.lastrowid
    plan_by = {p["idx"]: p for p in result["plans"]}
    conn.executemany("INSERT INTO sim_people VALUES (?,?,?,?,?,?,?)",
                     [(rid, i, *(meta[i][1:] if i in meta else (f"Person {i + 1}", plan_by.get(i, {}).get("floor", "floor-1"), None, None, None))) for i in idxs])
    conn.executemany("INSERT INTO person(run_id,person_id,character,profile,spawn_region) VALUES (?,?,?,?,?)",
                     [(rid, f"sim:{rid}:{i}", (meta[i][5] if i in meta else None),
                       json.dumps({"mode": "evacuation", "exit": plan_by.get(i, {}).get("exit_id"), "risk": plan_by.get(i, {}).get("risk")}, separators=(",", ":")),
                       (meta[i][3] if i in meta else None)) for i in idxs])
    states, pos = [], []
    for t, rows in frames:
        for idx, x, y, yaw, st, act, spd, fl, z in rows:
            states.append((rid, t, f"sim:{rid}:{idx}", fl, x, y, yaw, spd, st, act))
            if abs(t - round(t)) < 1e-6:
                pos.append((rid, t, idx, x, y, z, yaw, st))
    conn.executemany("INSERT OR REPLACE INTO person_state(run_id,t,person_id,floor,x,y,heading,speed,state,activity) VALUES (?,?,?,?,?,?,?,?,?,?)", states)
    conn.executemany("INSERT INTO sim_positions(run_id,t,idx,x,y,z,yaw,state) VALUES (?,?,?,?,?,?,?,?)", pos)
    conn.execute("UPDATE sim_runs SET ended=? WHERE id=?", (datetime.now(timezone.utc).isoformat(timespec="seconds"), rid))
    conn.commit()
    return rid


def save_files(out_dir: Path, rid, result, evac_input):
    d = Path(out_dir) / f"run_{rid}"
    d.mkdir(parents=True, exist_ok=True)
    (d / "evac_input.json").write_text(json.dumps(evac_input, indent=1), encoding="utf-8")
    (d / "evac_plan.json").write_text(json.dumps({"run_id": rid, "plans": result["plans"]}, separators=(",", ":")), encoding="utf-8")
    (d / "evac_stats.json").write_text(json.dumps(result["stats"], indent=1), encoding="utf-8")
    return d
