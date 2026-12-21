"""AEGIS Phase 1b: build the automatic "Round" (guard patrol) route + corridor CCTV cameras.

Input : Backend/data/building/{plans.json, building_metadata.json, rooms.json, navigation.json}
Output: Backend/data/building/round.json     (patrol route: outdoor loops + every floor inside, with captions)
        Backend/data/building/cameras.json   (corridor / circulation cameras; room cameras are derived in the browser)

How it works (no IFC needed, everything comes from the files you already generated):
  1. For every floor the plan section (plans.json) is rasterised into a walkable grid (0.25 m cells).
     Walls / columns / windows / curtain walls / railings are obstacles, doors are openings.
  2. Outdoors: a loop is laid around every building mass (and around big courtyards) ~3.5 m from the walls,
     joined together with A*.  Every exit candidate (door that touches open space) becomes a stop with a caption
     "Exit N -> leads to Room X (then Room Y ...)" and the camera turns its head to look at the door.
  3. Indoors: for each floor the rooms are visited nearest-first, paths are A* on the grid (so they go through the
     real doors and corridors, never through walls) and smoothed.
  4. Floors 2 / 3 start at the stair that connects them to the floor below (a "cut" in the tour).

Run:  python Backend/tools/build_round.py            (about 1-3 min)
      python Backend/tools/build_round.py --start 0,-60      # choose where the outdoor loop starts (plan x,y)
"""
import argparse, heapq, json, math, time
from collections import deque
from pathlib import Path

import numpy as np
import shapely
from shapely.geometry import Polygon, Point, LineString
from shapely.ops import unary_union

D = Path(__file__).resolve().parents[1] / "data" / "building"
CELL = 0.25                 # m, grid resolution
CLEAR = 0.20                # m, clearance kept from walls (doors are ~0.9 m so 0.5 m stays open)
WALK_SOLID = {"IfcWall", "IfcWallStandardCase", "IfcColumn", "IfcWindow", "IfcCurtainWall", "IfcPlate", "IfcMember", "IfcRailing"}
CLOSED = WALK_SOLID - {"IfcRailing", "IfcMember"} | {"IfcDoor"}          # shell used to tell inside from outside
MASS = {"IfcWall", "IfcWallStandardCase", "IfcColumn", "IfcCurtainWall", "IfcWindow", "IfcDoor"}
LOOP_OFFSET = 3.5           # m between the walls and the outdoor path
MIN_ROOM_TOUR = 3.0         # m2, smaller voids (shafts, closets) are not visited
SPEED = 1.4                 # m/s walking speed stored in the file


def polys(e):
    for r in e["polys"]:
        p = Polygon(r[0], r[1:])
        yield p if p.is_valid else p.buffer(0)


def union_of(els, types):
    g = [q for e in els if e["type"] in types for q in polys(e)]
    return unary_union(g) if g else Polygon()


# ---------------------------------------------------------------- grid helpers
class Grid:
    def __init__(self, bounds, walk_solid, closed, rooms, lawns=None):
        x0, y0, x1, y1 = bounds
        self.x0, self.y0 = x0, y0
        self.nx, self.ny = int(math.ceil((x1 - x0) / CELL)) + 1, int(math.ceil((y1 - y0) / CELL)) + 1
        xs = x0 + np.arange(self.nx) * CELL
        ys = y0 + np.arange(self.ny) * CELL
        X, Y = np.meshgrid(xs, ys)                      # shape (ny, nx)
        fx, fy = X.ravel(), Y.ravel()
        infl = walk_solid.buffer(CLEAR) if not walk_solid.is_empty else walk_solid
        self.blocked = (shapely.contains_xy(infl, fx, fy) if not infl.is_empty else np.zeros(fx.shape, bool)).reshape(self.ny, self.nx)
        self.closed = (shapely.contains_xy(closed, fx, fy) if not closed.is_empty else np.zeros(fx.shape, bool)).reshape(self.ny, self.nx)
        self.free = ~self.blocked
        def _mask(geom):
            return shapely.contains_xy(geom, fx, fy).reshape(self.ny, self.nx) if geom is not None and not geom.is_empty else np.zeros((self.ny, self.nx), bool)
        # comfort: stay away from walls (camera needs room) and off the lawns (trees stand there)
        self.near1 = _mask(walk_solid.buffer(0.55)) if not walk_solid.is_empty else np.zeros((self.ny, self.nx), bool)
        self.near2 = _mask(walk_solid.buffer(0.95)) if not walk_solid.is_empty else np.zeros((self.ny, self.nx), bool)
        self.lawn = _mask(lawns)
        self.cost = (1.0 + 2.5 * self.near2 + 7.0 * self.near1 + 6.0 * self.lawn).astype(np.float32)
        self.outside = self._flood_outside()
        ru = unary_union(rooms) if rooms else Polygon()
        self.in_room = (shapely.contains_xy(ru, fx, fy) if not ru.is_empty else np.zeros(fx.shape, bool)).reshape(self.ny, self.nx)
        self.X, self.Y = X, Y

    def _flood_outside(self):
        ny, nx = self.ny, self.nx
        passable = ~self.closed
        out = np.zeros((ny, nx), bool)
        dq = deque()
        for i in range(nx):
            for j in (0, ny - 1):
                if passable[j, i] and not out[j, i]:
                    out[j, i] = True; dq.append((j, i))
        for j in range(ny):
            for i in (0, nx - 1):
                if passable[j, i] and not out[j, i]:
                    out[j, i] = True; dq.append((j, i))
        while dq:
            j, i = dq.popleft()
            for dj, di in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                b, a = j + dj, i + di
                if 0 <= b < ny and 0 <= a < nx and passable[b, a] and not out[b, a]:
                    out[b, a] = True; dq.append((b, a))
        return out

    def cell(self, x, y):
        return (int(round((y - self.y0) / CELL)), int(round((x - self.x0) / CELL)))

    def xy(self, c):
        return (self.x0 + c[1] * CELL, self.y0 + c[0] * CELL)

    def inb(self, c):
        return 0 <= c[0] < self.ny and 0 <= c[1] < self.nx

    def snap(self, x, y, radius=6.0):
        """nearest free cell to a plan point"""
        c = self.cell(x, y)
        if self.inb(c) and self.free[c]:
            return c
        r = int(radius / CELL)
        j0, j1, i0, i1 = max(c[0] - r, 0), min(c[0] + r + 1, self.ny), max(c[1] - r, 0), min(c[1] + r + 1, self.nx)
        sub = self.free[j0:j1, i0:i1]
        js, is_ = np.nonzero(sub)
        if not len(js):
            return None
        d = (js + j0 - c[0]) ** 2 + (is_ + i0 - c[1]) ** 2
        k = int(np.argmin(d))
        return (int(js[k] + j0), int(is_[k] + i0))

    def los(self, a, b):
        n = int(max(abs(b[0] - a[0]), abs(b[1] - a[1])) * 1.5) + 2
        js = np.rint(np.linspace(a[0], b[0], n)).astype(int)
        is_ = np.rint(np.linspace(a[1], b[1], n)).astype(int)
        # straight shortcut only if it stays clear of walls (a door may cost up to ~2 m of "near wall") and off the lawns
        return bool(self.free[js, is_].all()) and int(self.near1[js, is_].sum()) <= 8 and int(self.lawn[js, is_].sum()) <= 2

    def snap_good(self, x, y, radius=4.0):
        """nearest free cell that is NOT close to a wall and NOT on a lawn (falls back to plain snap)"""
        c = self.cell(x, y)
        r = int(radius / CELL)
        j0, j1, i0, i1 = max(c[0] - r, 0), min(c[0] + r + 1, self.ny), max(c[1] - r, 0), min(c[1] + r + 1, self.nx)
        if j1 > j0 and i1 > i0:
            sub = self.free[j0:j1, i0:i1] & ~self.near2[j0:j1, i0:i1] & ~self.lawn[j0:j1, i0:i1]
            js, is_ = np.nonzero(sub)
            if len(js):
                d = (js + j0 - c[0]) ** 2 + (is_ + i0 - c[1]) ** 2
                k = int(np.argmin(d))
                return (int(js[k] + j0), int(is_[k] + i0))
        return self.snap(x, y, radius)

    def astar(self, a, b, max_nodes=900000):
        if a == b:
            return [a]
        free, ny, nx = self.free, self.ny, self.nx
        S2 = 1.41421356
        g = {a: 0.0}
        came = {}
        h = lambda c: math.hypot(c[0] - b[0], c[1] - b[1])
        pq = [(h(a), 0.0, a)]
        seen = 0
        while pq:
            f, gc, cur = heapq.heappop(pq)
            if cur == b:
                path = [cur]
                while cur in came:
                    cur = came[cur]; path.append(cur)
                return path[::-1]
            if gc > g.get(cur, 1e18):
                continue
            seen += 1
            if seen > max_nodes:
                return None
            j, i = cur
            for dj, di, w in ((1, 0, 1), (-1, 0, 1), (0, 1, 1), (0, -1, 1), (1, 1, S2), (1, -1, S2), (-1, 1, S2), (-1, -1, S2)):
                q, p = j + dj, i + di
                if 0 <= q < ny and 0 <= p < nx and free[q, p]:
                    if w > 1 and not (free[j, p] and free[q, i]):
                        continue                          # no corner cutting
                    ng = gc + w * 0.5 * (float(self.cost[j, i]) + float(self.cost[q, p]))
                    nb = (q, p)
                    if ng < g.get(nb, 1e18):
                        g[nb] = ng; came[nb] = cur
                        heapq.heappush(pq, (ng + h(nb), ng, nb))
        return None

    def route(self, p0, p1):
        """plan-xy -> plan-xy polyline (list of [x,y]) or None"""
        a, b = self.snap_good(*p0, radius=1.5), self.snap_good(*p1, radius=1.5)
        if a is None or b is None:
            return None
        path = self.astar(a, b)
        if path is None:
            return None
        # string pulling
        out, i = [path[0]], 0
        while i < len(path) - 1:
            k = len(path) - 1
            while k > i + 1 and not self.los(path[i], path[k]):
                k -= 1
            out.append(path[k]); i = k
        return [list(self.xy(c)) for c in out]


def resample(pts, step):
    """points every `step` metres along the polyline (first and last kept)"""
    cum = [0.0]
    for p, q in zip(pts[:-1], pts[1:]):
        cum.append(cum[-1] + math.hypot(q[0] - p[0], q[1] - p[1]))
    total = cum[-1]
    if total < 1e-9:
        return [list(pts[0])]
    out, k = [], 0
    n = max(1, int(total // step))
    for m in range(n + 1):
        d = total * m / n
        while k < len(cum) - 2 and cum[k + 1] < d:
            k += 1
        seg = cum[k + 1] - cum[k] or 1.0
        t = (d - cum[k]) / seg
        out.append([pts[k][0] + (pts[k + 1][0] - pts[k][0]) * t, pts[k][1] + (pts[k + 1][1] - pts[k][1]) * t])
    return out


STAIR_W = 1.3


def run_axis(bb):
    """centre line (low end, high end) of a stair run from its 3D bounding box; diagonal runs (square bbox) run SW -> NE"""
    (x0, y0, _), (x1, y1, _) = bb
    cx, cy, dx, dy = (x0 + x1) / 2, (y0 + y1) / 2, x1 - x0, y1 - y0
    if min(dx, dy) > 0.6 * max(dx, dy):                       # rotated 45 deg
        half = max(0.5, ((dx + dy) / math.sqrt(2) - STAIR_W) / 2)
        u = (math.sqrt(0.5), math.sqrt(0.5))
    elif dx >= dy:
        half, u = max(0.5, dx / 2 - 0.15), (1.0, 0.0)
    else:
        half, u = max(0.5, dy / 2 - 0.15), (0.0, 1.0)
    return (cx - u[0] * half, cy - u[1] * half), (cx + u[0] * half, cy + u[1] * half)


def stair_points(run1, run2, z0, rise=3.0):
    """one U-shaped stair (two runs and a landing) climbed from floor z0 to z0+rise -> [[x, y, z], ...]"""
    a1, b1 = run_axis(run1)                                   # run 1: a1 (bottom) -> b1 (landing)
    a2, b2 = run_axis(run2)
    if math.dist(a2, b1) > math.dist(b2, b1):                 # run 2 starts at the end that is next to the landing
        a2, b2 = b2, a2
    u1 = ((b1[0] - a1[0]), (b1[1] - a1[1])); n1 = math.hypot(*u1) or 1.0; u1 = (u1[0] / n1, u1[1] / n1)
    u2 = ((b2[0] - a2[0]), (b2[1] - a2[1])); n2 = math.hypot(*u2) or 1.0; u2 = (u2[0] / n2, u2[1] / n2)
    pre = (a1[0] - u1[0] * 0.9, a1[1] - u1[1] * 0.9)
    post = (b2[0] + u2[0] * 0.9, b2[1] + u2[1] * 0.9)
    mid = rise / 2
    return [[pre[0], pre[1], z0], [a1[0], a1[1], z0], [b1[0], b1[1], z0 + mid], [a2[0], a2[1], z0 + mid], [b2[0], b2[1], z0 + rise], [post[0], post[1], z0 + rise]]


def plen(pts):
    return sum(math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]) for i in range(len(pts) - 1))


def arc_pos(pts, x, y):
    """arc length of the point on the polyline nearest to (x, y) and the distance to it"""
    best, bs, acc = 1e18, 0.0, 0.0
    for i in range(len(pts) - 1):
        ax, ay = pts[i]; bx, by = pts[i + 1]
        dx, dy = bx - ax, by - ay
        L2 = dx * dx + dy * dy
        t = 0 if L2 == 0 else max(0, min(1, ((x - ax) * dx + (y - ay) * dy) / L2))
        px, py = ax + t * dx, ay + t * dy
        d = math.hypot(x - px, y - py)
        if d < best:
            best, bs = d, acc + t * math.sqrt(L2)
        acc += math.sqrt(L2)
    return bs, best


def join(a, b):
    """concatenate two polylines (drop duplicated joint)"""
    if not a:
        return b
    if not b:
        return a
    return a + (b[1:] if math.hypot(a[-1][0] - b[0][0], a[-1][1] - b[0][1]) < 0.05 else b)


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="", help="plan x,y where the outdoor loop should start")
    ap.add_argument("--min-room", type=float, default=MIN_ROOM_TOUR)
    ap.add_argument("--gate-exit", default="EXIT-02", help="main entrance the round starts from")
    ap.add_argument("--gate", default="", help="x,y of the main gate where the round starts (plan metres); default: the north edge of the parking, in line with the main entrance")
    a = ap.parse_args()
    a_args = a
    t0 = time.time()
    plans = json.loads((D / "plans.json").read_text(encoding="utf-8"))["floors"]
    meta = json.loads((D / "building_metadata.json").read_text(encoding="utf-8"))
    rooms = json.loads((D / "rooms.json").read_text(encoding="utf-8"))
    nav = json.loads((D / "navigation.json").read_text(encoding="utf-8"))
    floors = [f for f in meta["floors"] if f["kind"] == "occupied"]
    # lawns (trees are planted there by the viewer): bounding boxes of the green slabs, avoided by the outdoor route
    GREEN = "\u0645\u0633\u0627\u062d\u0627\u062a \u062e\u0636\u0631\u0627\u0621"
    lawn_boxes = [shapely.box(e["bbox"][0][0], e["bbox"][0][1], e["bbox"][1][0], e["bbox"][1][1]) for e in meta["elements"]
                  if e.get("ifc_type") == "IfcSlab" and GREEN in str(e.get("name", "")) and e.get("bbox")]
    lawns = unary_union(lawn_boxes) if lawn_boxes else Polygon()
    print(f"lawn slabs avoided: {len(lawn_boxes)}", flush=True)
    walk_json = json.loads((D / "walkable.json").read_text(encoding="utf-8")) if (D / "walkable.json").exists() else {}
    # the real stair (3 floors) : its runs per floor, read from the IFC flights
    stair_runs = {}
    for e in meta["elements"]:
        if e.get("ifc_type") == "IfcStairFlight" and e.get("bbox") and math.hypot((e["bbox"][0][0] + e["bbox"][1][0]) / 2 - 75.2, (e["bbox"][0][1] + e["bbox"][1][1]) / 2 - 0.7) < 3.0:
            run = "2" if str(e.get("name", "")).strip().endswith("Run 2") else "1"
            stair_runs.setdefault(e["floor"], {})[run] = e["bbox"]
    print("stair runs found:", {k: sorted(v) for k, v in stair_runs.items()}, flush=True)
    room_by = {r["id"]: r for r in rooms}
    rpoly = {r["id"]: Polygon(r["polygon"]).buffer(0) for r in rooms}
    nbrs = {}
    for e in nav["edges"]:
        nbrs.setdefault(e["from"], set()).add(e["to"]); nbrs.setdefault(e["to"], set()).add(e["from"])
    rname = lambda rid: ("Corridor / open area" if str(rid).startswith("circulation") else room_by[rid]["name"]) if rid in room_by or str(rid).startswith("circulation") else str(rid)
    doors_by_floor = {}
    for d in nav["doors"]:
        doors_by_floor.setdefault(d["floor"], []).append(d)

    segments, cams, skipped_total = [], [], 0
    grids = {}
    out_end = None

    for fl in floors:
        fid = fl["id"]; fname = fl["name"]
        els = plans[fid]["elements"]
        walk = union_of(els, WALK_SOLID)
        closed = union_of(els, CLOSED)
        frooms = [r for r in rooms if r["floor"] == fid]
        mass = union_of(els, MASS)
        core = mass if not mass.is_empty else walk
        minx, miny, maxx, maxy = core.bounds
        margin = 14 if fid == floors[0]["id"] else 3
        g = Grid((minx - margin, miny - margin, maxx + margin, maxy + margin), walk, closed, [rpoly[r["id"]] for r in frooms], lawns if fid == floors[0]["id"] else None)
        grids[fid] = g
        print(f"[{fid}] grid {g.nx}x{g.ny}  free={g.free.mean():.0%}  outside={g.outside.mean():.0%}  ({time.time()-t0:.0f}s)", flush=True)

        # ---------------- corridor cameras (free interior cells that are not inside any room)
        corr = g.free & ~g.outside & ~g.in_room & ~g.closed
        wall08 = shapely.contains_xy(closed.buffer(0.8), g.X.ravel(), g.Y.ravel()).reshape(g.ny, g.nx) if not closed.is_empty else np.zeros_like(corr)
        cand = np.argwhere(corr & ~wall08)[:: max(1, int(1.0 / CELL))]
        picked = []
        rng = np.random.default_rng(7)
        for idx in rng.permutation(len(cand)):
            j, i = cand[idx]
            x, y = g.xy((j, i))
            if all(math.hypot(x - px, y - py) > 11 for px, py in picked):
                picked.append((x, y))
        for n, (x, y) in enumerate(sorted(picked, key=lambda p: (round(-p[1] / 12), p[0])), 1):
            best, bdir = -1, 0
            for k in range(24):
                ang = k * math.pi / 12
                L = 0.0
                while L < 30:
                    c = g.cell(x + math.cos(ang) * (L + 0.5), y + math.sin(ang) * (L + 0.5))
                    if not g.inb(c) or g.closed[c] or g.blocked[c]:
                        break
                    L += 0.5
                if L > best:
                    best, bdir = L, ang
            tgt = [round(x + math.cos(bdir) * max(best, 3) * 0.9, 2), round(y + math.sin(bdir) * max(best, 3) * 0.9, 2)]
            cams.append({"id": f"cam-corr-{fid[-1]}-{n:02d}", "name": f"Corridor {fid[-1]}.{n:02d}", "kind": "corridor", "floor": fid,
                         "position": [round(x, 2), round(y, 2)], "target": tgt, "fov": 70, "view_len_m": round(best, 1)})
        print(f"[{fid}] corridor cameras: {sum(1 for c in cams if c['floor']==fid)}", flush=True)

        continue

    # =====================================================================================================
    # THE ROUND:  main gate -> main building (every room, then stairs up through the floors and back down)
    #             -> exit -> garden -> next building ... until all buildings are done
    # =====================================================================================================
    import re
    from collections import deque as _dq
    g1 = grids[floors[0]["id"]]
    fl_by = {f["id"]: f for f in floors}

    def reach(g, c0):
        seen = np.zeros_like(g.free)
        if c0 is None:
            return seen
        seen[c0] = True
        dq = _dq([c0])
        while dq:
            j, i = dq.popleft()
            for dj, di in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                q, p = j + dj, i + di
                if 0 <= q < g.ny and 0 <= p < g.nx and g.free[q, p] and not seen[q, p]:
                    seen[q, p] = True; dq.append((q, p))
        return seen

    def rt(g, p0, p1, what=""):
        r = g.route(p0, p1)
        if not r:
            print(f"   ! no walkable route {what} {tuple(round(v, 1) for v in p0)} -> {tuple(round(v, 1) for v in p1)} (straight line used)", flush=True)
            return [list(p0), list(p1)]
        return r

    comps = []
    for c in walk_json["floors"][0]["components"]:
        if c["area_m2"] > 100:
            comps.append((c["id"], Polygon(c["polygon"][0], c["polygon"][1:]).buffer(0)))
    exits_all = [e for e in walk_json["exits"] if e.get("floor") == floors[0]["id"]]
    for e in exits_all:
        e["_b"] = min(range(len(comps)), key=lambda k: comps[k][1].distance(Point(*e["position"])))
    start_exit = next((e for e in exits_all if e["id"] == a_args.gate_exit), exits_all[0])
    order = [start_exit["_b"]]
    cent = {k: comps[k][1].centroid for k in range(len(comps))}
    while len(order) < len({e["_b"] for e in exits_all}):
        last = cent[order[-1]]
        cand = [k for k in {e["_b"] for e in exits_all} if k not in order]
        order.append(min(cand, key=lambda k: last.distance(cent[k])))
    print("building order:", [comps[k][0] for k in order], flush=True)

    def runs_for(portal):
        els = [e for e in meta["elements"] if e.get("ifc_type") == "IfcStairFlight" and e.get("bbox")
               and math.hypot((e["bbox"][0][0] + e["bbox"][1][0]) / 2 - portal[0], (e["bbox"][0][1] + e["bbox"][1][1]) / 2 - portal[1]) < 3.6]
        fams = {}
        for e in els:
            if e["floor"] != floors[0]["id"]:
                continue
            fam = re.sub(r"\s*Run\s*\d+\s*$", "", str(e["name"]))
            fams.setdefault(fam, {})["2" if str(e["name"]).strip().endswith("Run 2") else "1"] = e["bbox"]
        fams = {k: v for k, v in fams.items() if "1" in v and "2" in v}
        if not fams:
            return {}
        best = min(fams.values(), key=lambda v: math.hypot((v["1"][0][0] + v["1"][1][0]) / 2 - portal[0], (v["1"][0][1] + v["1"][1][1]) / 2 - portal[1]))
        out = {floors[0]["id"]: best}
        for e in els:
            if e["floor"] == floors[0]["id"]:
                continue
            run = "2" if str(e["name"]).strip().endswith("Run 2") else "1"
            if abs(e["bbox"][0][0] - best[run][0][0]) < 0.5 and abs(e["bbox"][0][1] - best[run][0][1]) < 0.5:
                out.setdefault(e["floor"], {})[run] = e["bbox"]
        return {k: v for k, v in out.items() if "1" in v and "2" in v}

    def tour_rooms(g, fid, start_xy, bpoly, visited, end_xy=None):
        """visit every room of the floor that can be reached from start_xy (nearest first); returns points, events"""
        rooms_f = [r for r in rooms if r["floor"] == fid and r["kind"] == "room" and r["area_m2"] >= a_args.min_room and r["id"] not in visited]
        todo = [r for r in rooms_f if bpoly.contains(Point(*r["walk_point"][:2]))]
        n_all = len(todo)
        pos = list(start_xy); pts = [pos]; evs = []
        while todo:
            todo.sort(key=lambda r: math.hypot(r["walk_point"][0] - pos[0], r["walk_point"][1] - pos[1]))
            r = todo.pop(0)
            seg_pts = g.route(pos, r["walk_point"][:2])
            if not seg_pts:
                continue
            pts = join(pts, seg_pts); pos = pts[-1]; visited.add(r["id"])
            evs.append({"s": round(plen(pts), 2), "kind": "room", "look": None, "hold": 0.0, "radius": 0,
                        "caption": f"{r['name']} \u00b7 {r['area_m2']:.0f} m\u00b2", "room": r["id"]})
        if n_all - len(evs):
            print(f"   ! {fid}: {n_all - len(evs)} of {n_all} rooms in this building could not be reached on foot", flush=True)
        if end_xy is not None:
            pts = join(pts, rt(g, pos, end_xy, "to the end of the floor"))
        return pts, evs

    def add(seg_id, title, kind, fid, elev, pts, events=None):
        pts = [[round(p[0], 2), round(p[1], 2)] + ([round(p[2], 2)] if len(p) > 2 else []) for p in pts]
        if len(pts) < 2:
            return
        flat = [[p[0], p[1]] for p in pts]
        segments.append({"id": seg_id, "title": title, "kind": kind, "floor": fid, "elevation": elev, "cut": False,
                         "points": pts, "length_m": round(plen(flat), 1), "events": sorted(events or [], key=lambda e: e["s"])})

    if a_args.gate:
        gate = [float(v) for v in a_args.gate.split(",")]
    else:
        gate = [start_exit["position"][0], -51.0]               # north edge of the parking slab, in line with the main entrance
    print(f"round starts at the gate x={gate[0]:.1f} y={gate[1]:.1f}", flush=True)
    f1 = floors[0]["id"]
    # ---- 1) OUTDOOR ROUND FIRST: from the gate through the garden past every exit of every building
    cur = list(gate); out_pts = [list(gate)]
    out_ev = [{"s": 0.0, "kind": "info", "look": None, "hold": 0.0, "radius": 0, "caption": "Main gate \u2014 outdoor round around the buildings"}]
    todo_ex = list(exits_all)
    while todo_ex:
        e = min(todo_ex, key=lambda q: math.hypot(q["outdoor_entry"][0] - cur[0], q["outdoor_entry"][1] - cur[1]))
        todo_ex.remove(e)
        ent = list(e["outdoor_entry"][:2])
        out_pts = join(out_pts, rt(g1, cur, ent, "outdoor round"))
        out_ev.append({"s": round(plen(out_pts), 2), "kind": "exit", "look": list(e["position"][:2]), "hold": 0.0, "radius": 0,
                       "caption": f"{e['id']} \u2014 {'main entrance' if e['type'] == 'main_entrance' else 'exit'} of Building {order.index(e['_b']) + 1}", "exit_no": len(out_ev)})
        cur = ent
    add("outdoor-round", "Outdoor round \u2014 gate and all exits", "outdoor", f1, 0.0, out_pts, out_ev)
    print(f"outdoor round: {plen(out_pts):.0f} m, {len(out_ev) - 1} exits passed", flush=True)
    cur_is_gate = False
    visited = set(); n_out = n_in = 0
    for bi, k in enumerate(order, 1):
        bex = [e for e in exits_all if e["_b"] == k]
        entry = min(bex, key=lambda e: math.hypot(e["outdoor_entry"][0] - cur[0], e["outdoor_entry"][1] - cur[1]))
        ent = list(entry["outdoor_entry"][:2]); door = list(entry["position"][:2])
        # ---- walk outside (through the garden, off the lawns) to this building's entrance
        leg = rt(g1, cur, ent, "outdoors") if math.hypot(cur[0] - ent[0], cur[1] - ent[1]) > 0.5 else [cur, ent]
        leg = join(leg, [ent, door])
        n_out += 1
        add(f"outdoor-{n_out}", "Garden \u2192 " + f"Building {bi} ({entry['id']})", "outdoor", f1, 0.0, leg,
            [{"s": 0.0, "kind": "info", "look": None, "hold": 0.0, "radius": 0, "caption": ("Entering the site by the main gate" if cur_is_gate else "Walking through the garden") + f" \u2192 Building {bi}"},
             {"s": round(plen(leg), 2), "kind": "exit", "look": door, "hold": 0.0, "radius": 0, "caption": f"{entry['id']} \u2014 entrance of Building {bi}", "exit_no": bi}])
        cur_is_gate = False
        # ---- inside, floor 1
        c0 = g1.snap(door[0], door[1], 3.0)
        bpoly = comps[k][1].buffer(2.5)
        stair = None
        for st in walk_json["stairs"]:
            pc = st["portals"].get(f1, {}).get("center")
            cc = g1.snap(pc[0], pc[1], 6.0) if pc else None
            if cc is not None and bpoly.contains(Point(*pc)):
                rr = runs_for(pc)
                if rr:
                    stair = rr; break
        sp = {}
        if stair:
            for fid_k, runs in stair.items():
                sp[fid_k] = stair_points(runs["1"], runs["2"], fl_by[fid_k]["elevation"], 3.0)
        seq = [f["id"] for f in floors]
        up = []                       # floors reached by the stairs, in order
        for fid_k in seq[:-1]:
            if fid_k in sp:
                up.append(fid_k)
            else:
                break
        pos = list(g1.xy(c0)) if c0 else door
        end1 = sp[f1][0][:2] if (stair and f1 in sp) else None
        pts, evs = tour_rooms(g1, f1, pos, bpoly, visited, end1)
        n_in += 1
        add(f"indoor-{f1}-b{bi}", f"Building {bi} \u2014 Floor 1 inside", "indoor", f1, 0.0, [door] + pts, [{"s": 0.0, "kind": "info", "look": None, "hold": 0.0, "radius": 0, "caption": f"Inside Building {bi}"}] + evs)
        last_xy = pts[-1]
        # ---- up the stairs, one floor at a time
        top = f1
        for fid_k in up:
            nxt = seq[seq.index(fid_k) + 1]
            add(f"stairs-up-{fid_k}-b{bi}", f"Building {bi} \u2014 stairs up to {fl_by[nxt]['name']}", "stair", fid_k, fl_by[fid_k]["elevation"], sp[fid_k],
                [{"s": 0.0, "kind": "info", "look": None, "hold": 0.0, "radius": 0, "caption": f"Climbing to {fl_by[nxt]['name']}"}])
            gN = grids[nxt]
            start = sp[fid_k][-1][:2]
            cN = gN.snap(start[0], start[1], 6.0)
            if cN is None:
                print(f"   ! cannot place the start on {nxt} of Building {bi}", flush=True); top = nxt; break
            endN = sp[nxt][0][:2] if nxt in sp else (sp[fid_k][-1][:2])
            ptsN, evsN = tour_rooms(gN, nxt, list(gN.xy(cN)), bpoly, visited, endN)
            ptsN = [start] + ptsN
            add(f"indoor-{nxt}-b{bi}", f"Building {bi} \u2014 {fl_by[nxt]['name']} inside", "indoor", nxt, fl_by[nxt]["elevation"], ptsN,
                [{"s": 0.0, "kind": "info", "look": None, "hold": 0.0, "radius": 0, "caption": f"{fl_by[nxt]['name']} of Building {bi}"}] + evsN)
            print(f"   Building {bi} {nxt}: {plen(ptsN):.0f} m, {len(evsN)} rooms", flush=True)
            top = nxt
        # ---- back down to the street level
        if top != f1:
            down = []
            for fid_k in reversed(up[:seq.index(top)]):
                down += [[p[0], p[1], p[2]] for p in reversed(sp[fid_k])]
            add(f"stairs-down-b{bi}", f"Building {bi} \u2014 stairs down", "stair", top, fl_by[top]["elevation"], down,
                [{"s": 0.0, "kind": "info", "look": None, "hold": 0.0, "radius": 0, "caption": "Going back down"}])
            last_xy = down[-1][:2]
        # ---- leave through the exit that is nearest to the next building
        if bi < len(order):
            nxt_c = cent[order[bi]]
            ex2 = min(bex, key=lambda e: math.hypot(e["position"][0] - nxt_c.x, e["position"][1] - nxt_c.y))
        else:
            ex2 = min(bex, key=lambda e: math.hypot(e["position"][0] - last_xy[0], e["position"][1] - last_xy[1]))
        d2 = list(ex2["position"][:2]); e2 = list(ex2["outdoor_entry"][:2])
        back = join(rt(g1, last_xy, d2, "to the exit"), [d2, e2])
        add(f"leave-b{bi}", f"Building {bi} \u2014 leaving by {ex2['id']}", "indoor", f1, 0.0, back,
            [{"s": 0.0, "kind": "info", "look": None, "hold": 0.0, "radius": 0, "caption": f"Leaving Building {bi} by {ex2['id']}"}])
        cur = e2
        print(f"Building {bi} ({comps[k][0]}): done  [{len(visited)} rooms so far]", flush=True)

    total = sum(s["length_m"] for s in segments)
    out = {"version": 2, "speed_m_s": SPEED, "total_m": round(total, 1), "segments": segments}
    (D / "round.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    if cams:
      (D / "cameras.json").write_text(json.dumps({"corridor_cameras": cams}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"\nround.json: {len(segments)} segments, {total:.0f} m  (~{total/SPEED/60:.0f} min at normal speed, before stops)")
    print(f"cameras.json: {len(cams)} corridor cameras")


if __name__ == "__main__":
    main()
