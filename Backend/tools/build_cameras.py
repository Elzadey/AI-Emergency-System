"""Fixed CCTV camera layout for the whole site  ->  Backend/data/building/cctv_cameras.json
Every camera is a FIXED mount (position, aim point, lens FOV, resolution) so the camera-AI / simulation phases can use the
very same definitions as the 'eyes' of the models.
  room cameras     : in the corner furthest from the room centre, 2.5 m up, aimed at the middle of the room
  corridor cameras : above doors that open onto corridors / open areas, looking along the circulation space
  outdoor cameras  : on the facade at every exit/entrance of the round (from round.json), looking OUTWARD at the approach
Inputs : rooms.json, navigation.json, round.json (run build_round.py first), building_metadata.json
  python Backend/tools/build_cameras.py
"""
import json, math
from pathlib import Path
from shapely.geometry import Polygon, Point, LineString
from shapely.ops import unary_union

D = Path(__file__).resolve().parents[1] / "data" / "building"
CAM_H, AIM_H, OUT_H = 2.5, 0.9, 3.6
RES = [1920, 1080]


def load(n, default=None):
    p = D / n
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default


def room_cam(r, elev):
    pg = Polygon(r["polygon"]); c = Point(r["centroid"]); mid = (c.x, c.y) if pg.contains(c) else tuple(r["walk_point"][:2])
    best, pts = None, list(pg.exterior.coords)
    for vx, vy in pts[:: max(1, len(pts) // 60)]:
        dx, dy = mid[0] - vx, mid[1] - vy; d = math.hypot(dx, dy)
        if d < 1.5: continue
        k = min(0.9 / d, 0.45); px, py = vx + dx * k, vy + dy * k
        if not pg.contains(Point(px, py)): continue
        if all(pg.contains(Point(px + (mid[0] - px) * t / 8, py + (mid[1] - py) * t / 8)) for t in range(1, 9)) and (best is None or d > best[0]):
            best = (d, px, py)
    px, py = (best[1], best[2]) if best else (mid[0] - 0.01, mid[1])
    return {"id": f"cam-{r['id']}", "name": "CAM " + r["id"].replace("room-", ""), "label": r["name"], "kind": "room", "floor": r["floor"], "room": r["id"],
            "area": r["area_m2"], "pos": [round(px, 2), round(py, 2), elev + CAM_H], "target": [round(mid[0], 2), round(mid[1], 2), elev + AIM_H], "fov": 80 if r["area_m2"] < 30 else 70}


def free_len(solid, x, y, vx, vy, reach=16.0):
    """metres of open space in front of (x, y) along (vx, vy) before the first wall / column / glazing"""
    ray = LineString([(x, y), (x + vx * reach, y + vy * reach)]); hit = ray.intersection(solid)
    if hit.is_empty: return reach
    return Point(x, y).distance(hit)


def main():
    rooms, nav, rnd, meta = load("rooms.json", []), load("navigation.json", {}), load("round.json", {}), load("building_metadata.json", {})
    floors = {f["id"]: f["elevation"] for f in meta["floors"]}
    rdoor = {r["id"]: r for r in rooms}; corr = []
    cams = [room_cam(r, floors[r["floor"]]) for r in rooms if r["kind"] == "room" and r["area_m2"] >= 6]
    nroom = len(cams)
    plans = load("plans.json", {}); SOL = {"IfcWall", "IfcWallStandardCase", "IfcColumn", "IfcWindow", "IfcPlate", "IfcCurtainWall"}
    solids = {fid: unary_union([Polygon(r[0], r[1:]).buffer(0) for e in pl["elements"] if e["type"] in SOL for r in e["polys"]]) for fid, pl in plans["floors"].items()}
    solid = solids["floor-1"]
    # exterior doors = doors named in the outdoor round's exit stops
    ext_doors, outs = set(), []
    for seg in rnd.get("segments", []):
        if seg["kind"] != "outdoor": continue
        pts = seg["points"]; cum = [0.0]
        for a, b in zip(pts, pts[1:]): cum.append(cum[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))
        for ev in seg["events"]:
            if ev.get("kind") != "exit": continue
            ext_doors.update(ev.get("doors", []))
            i = min(range(len(cum)), key=lambda k: abs(cum[k] - ev["s"])); P = pts[i]; L = ev["look"]
            cands = []
            vx, vy = P[0] - L[0], P[1] - L[1]; n = math.hypot(vx, vy) or 1; cands.append((vx / n, vy / n))
            near = [rdoor[r] for r in ev.get("rooms", []) if r in rdoor]
            if near:
                rc = min(near, key=lambda r: math.hypot(r["centroid"][0] - L[0], r["centroid"][1] - L[1]))["centroid"]
                wx, wy = L[0] - rc[0], L[1] - rc[1]; m = math.hypot(wx, wy) or 1; cands.append((wx / m, wy / m))
            best = max(cands, key=lambda d: free_len(solid, L[0] + d[0] * 0.6, L[1] + d[1] * 0.6, d[0], d[1]))
            fl = free_len(solid, L[0] + best[0] * 0.6, L[1] + best[1] * 0.6, best[0], best[1])
            if fl >= 8.0: outs.append((L, best[0], best[1], ev, fl))
    # corridor cameras
    for d in nav.get("doors", []):
        if not d.get("touches_open_space") or d["id"] in ext_doors or not d["rooms"]: continue
        r = rdoor.get(d["rooms"][0]);
        if not r: continue
        vx, vy = d["position"][0] - r["centroid"][0], d["position"][1] - r["centroid"][1]; n = math.hypot(vx, vy) or 1; vx, vy = vx / n, vy / n
        e = floors[d["floor"]]
        if any(c["floor"] == d["floor"] and math.hypot(c["pos"][0] - d["position"][0], c["pos"][1] - d["position"][1]) < 9 for c in corr): continue
        fl = free_len(solids[d["floor"]], d["position"][0] + vx * 0.5, d["position"][1] + vy * 0.5, vx, vy, 9.0)
        if fl < 4.0: continue            # camera would stare at a wall
        corr.append({"kind": "corridor", "floor": d["floor"], "pos": [round(d["position"][0] + vx * 0.4, 2), round(d["position"][1] + vy * 0.4, 2), e + CAM_H + 0.1],
                     "target": [round(d["position"][0] + vx * min(9, fl), 2), round(d["position"][1] + vy * min(9, fl), 2), e + 1.0], "fov": 75, "area": 0, "room": None})
    per = {}
    for c in sorted(corr, key=lambda c: (c["floor"], c["pos"][1], c["pos"][0])):
        k = c["floor"][-1]; per[k] = per.get(k, 0) + 1; c["id"] = f"cam-corr-{k}-{per[k]:02d}"; c["name"] = f"CAM C{k}-{per[k]:02d}"; c["label"] = f"Corridor {k}.{per[k]:02d}"; cams.append(c)
    # outdoor cameras (deduplicated: one per ~14 m of facade)
    o = 0
    for L, vx, vy, ev, fl in outs:
        pos = [L[0] + vx * 0.5, L[1] + vy * 0.5]
        if any(c["kind"] == "outdoor" and math.hypot(c["pos"][0] - pos[0], c["pos"][1] - pos[1]) < 14 for c in cams): continue
        o += 1
        cams.append({"id": f"cam-out-{o:02d}", "name": f"CAM OUT-{o:02d}", "label": f"Entrance {ev['exit_no']} (outside)", "kind": "outdoor", "floor": "outdoor", "room": None, "area": 0,
                     "pos": [round(pos[0], 2), round(pos[1], 2), OUT_H], "target": [round(L[0] + vx * min(14, fl * 0.85), 2), round(L[1] + vy * min(14, fl * 0.85), 2), 0.6], "fov": 85,
                     "covers_rooms": ev.get("rooms", [])})
    for c in cams: c.setdefault("resolution", RES); c["mount"] = "ceiling" if c["kind"] != "outdoor" else "facade"; c["static"] = True
    out = {"note": "Fixed CCTV cameras. pos/target are plan coordinates (x, y) + absolute height z in metres; 3D position = (x, z, -y).", "resolution": RES, "cameras": cams}
    (D / "cctv_cameras.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    import collections; print("cameras:", len(cams), dict(collections.Counter((c["kind"], c["floor"]) for c in cams)))


if __name__ == "__main__":
    main()
