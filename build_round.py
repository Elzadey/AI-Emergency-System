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
    def __init__(self, bounds, walk_solid, closed, rooms):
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
        return bool(self.free[js, is_].all())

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
                    ng = gc + w
                    nb = (q, p)
                    if ng < g.get(nb, 1e18):
                        g[nb] = ng; came[nb] = cur
                        heapq.heappush(pq, (ng + h(nb), ng, nb))
        return None

    def route(self, p0, p1):
        """plan-xy -> plan-xy polyline (list of [x,y]) or None"""
        a, b = self.snap(*p0), self.snap(*p1)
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
    a = ap.parse_args()
    t0 = time.time()
    plans = json.loads((D / "plans.json").read_text(encoding="utf-8"))["floors"]
    meta = json.loads((D / "building_metadata.json").read_text(encoding="utf-8"))
    rooms = json.loads((D / "rooms.json").read_text(encoding="utf-8"))
    nav = json.loads((D / "navigation.json").read_text(encoding="utf-8"))
    floors = [f for f in meta["floors"] if f["kind"] == "occupied"]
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
        g = Grid((minx - margin, miny - margin, maxx + margin, maxy + margin), walk, closed, [rpoly[r["id"]] for r in frooms])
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

        # ---------------- OUTDOOR (ground floor only)
        if fid == floors[0]["id"]:
            shell = unary_union([q for e in els if e["type"] in MASS for q in polys(e)]).buffer(2.0)
            parts = [p for p in (shell.geoms if hasattr(shell, "geoms") else [shell]) if p.area > 150]
            loops = []
            for p in sorted(parts, key=lambda q: -q.area):
                ring = p.buffer(LOOP_OFFSET, join_style=1).exterior
                loops.append(("Building exterior", ring))
                for hole in p.buffer(LOOP_OFFSET, join_style=1).interiors:
                    hp = Polygon(hole)
                    if hp.area > 60:
                        inner = hp.buffer(-2.5)
                        if not inner.is_empty and inner.geom_type == "Polygon":
                            loops.append(("Courtyard", inner.exterior))
            print(f"outdoor: {len(parts)} building masses, {len(loops)} loops", flush=True)
            # start point
            sx, sy = (map(float, a.start.split(","))) if a.start else (((minx + maxx) / 2), miny - 8)
            cur = (sx, sy)
            path, titles = [], []
            remaining = list(loops)
            while remaining:
                # next loop = the one whose nearest vertex is closest to the current position
                def dist_loop(L):
                    return L[1].distance(Point(*cur))
                L = min(remaining, key=dist_loop); remaining.remove(L)
                ring = L[1]
                pts = [list(c) for c in ring.simplify(0.4).coords]
                # rotate ring so it starts at the vertex nearest to cur
                k = min(range(len(pts) - 1), key=lambda i: math.hypot(pts[i][0] - cur[0], pts[i][1] - cur[1]))
                pts = pts[k:-1] + pts[:k] + [pts[k]]
                # keep only parts that are walkable, route around the rest
                good = []
                for pt in pts:
                    c = g.snap(pt[0], pt[1], 2.5)
                    if c is not None:
                        good.append(list(g.xy(c)))
                loop = []
                for p0, p1 in zip(good[:-1], good[1:]):
                    ca, cb = g.cell(*p0), g.cell(*p1)
                    if g.inb(ca) and g.inb(cb) and g.los(ca, cb):
                        loop = join(loop, [p0, p1])
                    else:
                        r = g.route(p0, p1)
                        loop = join(loop, r if r else [p0, p1])
                if not loop:
                    continue
                link = g.route(list(cur), loop[0]) if path else [list(cur), loop[0]]
                path = join(path, join(link or [list(cur), loop[0]], loop))
                cur = tuple(loop[-1])
            out_end = cur
            # ---- exit events
            ex = [e for e in nav["exit_candidates"] if e["floor"] == fid]
            evs = []
            for e in ex:
                s, dist = arc_pos(path, e["position"][0], e["position"][1])
                if dist > 12:
                    continue
                evs.append((s, dist, e))
            evs.sort(key=lambda t: t[0])
            events, last_s = [], -99
            for s, dist, e in evs:
                names = [rname(r) for r in e["rooms"]] or ["outside"]
                onward = set()
                for r in e["rooms"]:
                    onward |= {n for n in nbrs.get(r, set()) if n not in e["rooms"]}
                if events and s - last_s < 3.0:                          # merge doors that are next to each other
                    events[-1]["caption"] += f" · +{names[0]}"
                    events[-1]["doors"].append(e["door"])
                    continue
                n = len(events) + 1
                cap = f"Exit / entrance {n}: leads into {' / '.join(names)}"
                if onward:
                    cap += f" → then {', '.join(sorted(rname(o) for o in onward)[:3])}"
                events.append({"s": round(s, 2), "kind": "exit", "look": [e["position"][0], e["position"][1]], "hold": 2.2,
                               "radius": 7.0, "caption": cap, "doors": [e["door"]], "rooms": e["rooms"], "exit_no": n})
                last_s = s
            for ev in events:
                ev["doors"] = list(dict.fromkeys(ev["doors"]))
            segments.append({"id": "outdoor", "title": "Outdoor round — building perimeter & courtyards", "kind": "outdoor", "floor": fid,
                             "elevation": fl["elevation"], "cut": False, "points": [[round(x, 2), round(y, 2)] for x, y in path],
                             "length_m": round(plen(path), 1), "events": events})
            print(f"outdoor route {plen(path):.0f} m, {len(events)} exit stops ({time.time()-t0:.0f}s)", flush=True)

        # ---------------- INDOOR
        todo = [r for r in frooms if r["area_m2"] >= a.min_room and r["kind"] == "room"]
        fdoors = {d["id"]: d for d in doors_by_floor.get(fid, [])}
        # entry point
        if fid == floors[0]["id"]:
            exs = [e for e in nav["exit_candidates"] if e["floor"] == fid]
            ref = out_end or (0, 0)
            ent = min(exs, key=lambda e: math.hypot(e["position"][0] - ref[0], e["position"][1] - ref[1])) if exs else None
            start = (ent["position"][0], ent["position"][1]) if ent else tuple(todo[0]["walk_point"][:2])
            cut, entry_caption = False, "Entering the building through the nearest entrance"
        else:
            st = [s for s in nav["stairs"] if fid in s["connects_floors"]]
            prev = floors[floors.index(fl) - 1]["id"]
            st = [s for s in st if prev in s["connects_floors"]] or st
            ref = segments[-1]["points"][-1] if segments else (0, 0)
            sx = min(st, key=lambda s: math.hypot(s["center"][0] - ref[0], s["center"][1] - ref[1])) if st else None
            start = tuple(sx["center"]) if sx else tuple(todo[0]["walk_point"][:2])
            cut, entry_caption = True, f"Taking the stairs up to {fname}" + (f" ({sx['id']})" if sx else "")
        c0 = g.snap(*start, radius=8)
        if c0 is None:
            print(f"[{fid}] cannot place start point, skipping floor"); continue
        pos = list(g.xy(c0))
        pts = [pos]
        events = [{"s": 0.0, "kind": "info", "look": None, "hold": 1.8, "radius": 0, "caption": entry_caption}]
        used_doors, skipped = set(), 0
        remaining = todo[:]
        while remaining:
            remaining.sort(key=lambda r: math.hypot(r["walk_point"][0] - pos[0], r["walk_point"][1] - pos[1]))
            nxt = None
            for r in remaining[:6]:
                rt = g.route(pos, r["walk_point"][:2])
                if rt:
                    nxt = (r, rt); break
            if nxt is None:
                skipped += len(remaining[:6]); remaining = remaining[6:]; continue
            r, rt = nxt; remaining.remove(r)
            base = plen(pts)
            # doors passed on the way (events w/o stopping the head)
            for d in fdoors.values():
                if d["id"] in used_doors:
                    continue
                s, dist = arc_pos(rt, d["position"][0], d["position"][1])
                if dist < 0.9:
                    used_doors.add(d["id"])
                    names = [rname(q) for q in d["rooms"]]
                    if len(names) == 2:
                        txt = f"Door: {names[0]} ⇄ {names[1]}"
                    elif len(names) == 1:
                        txt = f"Door: {names[0]} ⇄ corridor / outside"
                    else:
                        txt = "Door"
                    events.append({"s": round(base + s, 2), "kind": "door", "look": None, "hold": 0.0, "radius": 0, "caption": txt, "door": d["id"]})
            pts = join(pts, rt)
            pos = pts[-1]
            my = [fdoors[x] for x in r["doors"] if x in fdoors]
            look = None
            if my:
                dd = min(my, key=lambda d: math.hypot(d["position"][0] - pos[0], d["position"][1] - pos[1]))
                if math.hypot(dd["position"][0] - pos[0], dd["position"][1] - pos[1]) > 0.8:
                    look = [dd["position"][0], dd["position"][1]]
            onward = sorted({rname(n) for n in nbrs.get(r["id"], set())})
            cap = f"{r['name']} · {r['area_m2']:.0f} m² · {len(r['doors'])} door(s)"
            if onward:
                cap += " → connects to " + ", ".join(onward[:4])
            events.append({"s": round(plen(pts), 2), "kind": "room", "look": look, "hold": 1.4, "radius": 4.0, "caption": cap, "room": r["id"]})
        skipped_total += skipped
        events.sort(key=lambda e: e["s"])
        segments.append({"id": f"indoor-{fid}", "title": f"{fname} — inside (all rooms, doors & corridors)", "kind": "indoor", "floor": fid,
                         "elevation": fl["elevation"], "cut": cut, "points": [[round(x, 2), round(y, 2)] for x, y in pts],
                         "length_m": round(plen(pts), 1), "events": events})
        print(f"[{fid}] indoor route {plen(pts):.0f} m, {sum(1 for e in events if e['kind']=='room')} rooms, {len(used_doors)} doors, skipped {skipped}  ({time.time()-t0:.0f}s)", flush=True)

    total = sum(s["length_m"] for s in segments)
    out = {"version": 1, "speed_m_s": SPEED, "total_m": round(total, 1), "segments": segments}
    (D / "round.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    (D / "cameras.json").write_text(json.dumps({"corridor_cameras": cams}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"\nround.json: {len(segments)} segments, {total:.0f} m  (~{total/SPEED/60:.0f} min at normal speed, before stops)")
    print(f"cameras.json: {len(cams)} corridor cameras")


if __name__ == "__main__":
    main()
