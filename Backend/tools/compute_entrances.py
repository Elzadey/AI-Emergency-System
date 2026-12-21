"""Ground-floor ENTRANCE candidates computed from the IFC section (plans.json) -> Backend/data/building/entrances.json
(Phase 2.1: the user then confirms which ones are real emergency exits in the Validate screen.)
 1. Rasterise the floor-1 section at 0.25 m.  Solid = walls/columns/windows/glazing; doors are passable.
 2. Exterior = the biggest open region reachable from site paving WITH doors treated as closed.
 3. An ENTRANCE = a door that touches the exterior on one side and an interior region on the other.
 Output: Backend/data/building/entrances.json
  pip install scipy scikit-image
  python Backend/tools/compute_tour.py
"""
import json, math, time
from pathlib import Path
import numpy as np, shapely
from shapely.geometry import Polygon
from shapely.ops import unary_union
from scipy import ndimage as ndi
from skimage.graph import route_through_array

D = Path(__file__).resolve().parents[1] / "data" / "building"
FLOOR, CELL, R = "floor-1", 0.25, 0.30
SOLID = {"IfcWall", "IfcWallStandardCase", "IfcColumn", "IfcWindow", "IfcPlate", "IfcMember", "IfcCurtainWall"}
MIN_INTERIOR_M2 = 12.0


def polys(e):
    for r in e["polys"]:
        p = Polygon(r[0], r[1:]); yield p if p.is_valid else p.buffer(0)


def smooth(pts, step=0.45):
    p = np.array(pts, float)
    if len(p) > 4:
        k = 5; pad = np.vstack([np.repeat(p[:1], k // 2, 0), p, np.repeat(p[-1:], k // 2, 0)])
        p = np.array([pad[i:i + k].mean(0) for i in range(len(p))]); p[0], p[-1] = pts[0], pts[-1]
    out = [p[0]]
    for a, b in zip(p[:-1], p[1:]):
        d = np.linalg.norm(b - a); n = max(1, int(d // step))
        for t in range(1, n + 1): out.append(a + (b - a) * t / n)
    return np.array(out)


def main():
    t0 = time.time()
    plans = json.loads((D / "plans.json").read_text(encoding="utf-8")); meta = json.loads((D / "building_metadata.json").read_text(encoding="utf-8"))
    elev = next(f["elevation"] for f in meta["floors"] if f["id"] == FLOOR)
    els = plans["floors"][FLOOR]["elements"]
    solid = unary_union([q for e in els if e["type"] in SOLID for q in polys(e)])
    door_polys = {e["id"]: unary_union(list(polys(e))) for e in els if e["type"] == "IfcDoor"}
    core = [p for e in els if e["type"] in ("IfcWall", "IfcWallStandardCase", "IfcDoor") for p in polys(e)]
    bx = np.array([p.bounds for p in core]); q = lambda a, p: np.percentile(a, p)
    x0, x1, y0, y1 = q(bx[:, 0], 0.5) - 12, q(bx[:, 2], 99.5) + 12, q(bx[:, 1], 0.5) - 12, q(bx[:, 3], 99.5) + 12
    nx, ny = int((x1 - x0) / CELL), int((y1 - y0) / CELL)
    X, Y = np.meshgrid(x0 + (np.arange(nx) + .5) * CELL, y0 + (np.arange(ny) + .5) * CELL)
    print(f"grid {nx}x{ny} = {nx*ny/1e6:.2f} M cells", flush=True)
    S = shapely.contains_xy(solid.buffer(0.02), X, Y)
    Dm = shapely.contains_xy(unary_union(list(door_polys.values())).buffer(0.08), X, Y) & ~S
    print(f"rasterised {time.time()-t0:.0f}s", flush=True)
    dist = ndi.distance_transform_edt(~S) * CELL
    ci = lambda x, y: (int((y - y0) / CELL), int((x - x0) / CELL))
    # exterior: flood from site paving with doors closed
    lab, _ = ndi.label(~(S | Dm)); sizes = np.bincount(lab.ravel()); sizes[0] = 0
    seeds = [e["center"] for e in meta["elements"] if e["ifc_type"] == "IfcSlab" and any(k in (e["name"] or "") for k in ("رصيف", "باركينج", "مسارات"))]
    cand = {}
    for cx, cy, *_ in seeds:
        i, j = ci(cx, cy)
        if 0 <= i < ny and 0 <= j < nx and lab[i, j]: cand[lab[i, j]] = sizes[lab[i, j]]
    E = max(cand, key=cand.get); Emask = lab == E
    print(f"exterior region {sizes[E]*CELL*CELL:.0f} m2 (candidates {len(cand)})", flush=True)
    interior_free = ~S & ~Emask
    ilab, _ = ndi.label(interior_free); isz = np.bincount(ilab.ravel()); isz[0] = 0
    good = {l for l, s in enumerate(isz) if s * CELL * CELL >= MIN_INTERIOR_M2 and l}
    ok = (dist > R)
    base = 1 + 5 * np.clip(1.2 - dist, 0, 1.2) / 1.2

    def cell_near(mask, cx, cy, rad=1.4):
        i0, i1, j0, j1 = max(ci(cx, cy)[0] - int(rad / CELL), 0), min(ci(cx, cy)[0] + int(rad / CELL) + 1, ny), max(ci(cx, cy)[1] - int(rad / CELL), 0), min(ci(cx, cy)[1] + int(rad / CELL) + 1, nx)
        sub = mask[i0:i1, j0:j1] & ok[i0:i1, j0:j1]
        if not sub.any(): return None
        ii, jj = np.nonzero(sub); d = np.hypot(X[i0:i1, j0:j1][ii, jj] - cx, Y[i0:i1, j0:j1][ii, jj] - cy); k = d.argmin()
        return (i0 + ii[k], j0 + jj[k])

    ent = []
    for did, dp in door_polys.items():
        c = dp.centroid; out_c = cell_near(Emask, c.x, c.y)
        if out_c is None: continue
        inmask = np.isin(ilab, list(good)); in_c = cell_near(inmask, c.x, c.y)
        if in_c is None: continue
        ox, oy = x0 + (out_c[1] + .5) * CELL, y0 + (out_c[0] + .5) * CELL; ix, iy = x0 + (in_c[1] + .5) * CELL, y0 + (in_c[0] + .5) * CELL
        if math.hypot(ox - ix, oy - iy) > 4.5: continue          # both sides must really be at this door
        ent.append({"door": did, "position": [round(c.x, 3), round(c.y, 3), elev], "outside": [round(ox, 2), round(oy, 2)],
                    "inside": [round(ix, 2), round(iy, 2)], "component": int(ilab[in_c])})
    print(f"entrances: {len(ent)} in {len(set(e['component'] for e in ent))} interior regions ({time.time()-t0:.0f}s)", flush=True)

    rooms = json.loads((D / "rooms.json").read_text(encoding="utf-8")) if (D / "rooms.json").exists() else []
    rp = [(r, Polygon(r["polygon"])) for r in rooms if r["floor"] == FLOOR]
    from shapely.geometry import Point
    for e in ent:
        hit = [(r["area_m2"], r["id"]) for r, pg in rp if pg.buffer(0.4).contains(Point(*e["inside"]))]
        e["room"] = min(hit)[1] if hit else None
        dp = door_polys[e["door"]]; b = dp.bounds; e["door_width_m"] = round(max(b[2] - b[0], b[3] - b[1]), 2)
    ent.sort(key=lambda e: (round(e["position"][1] / 6), e["position"][0]))        # south -> north, west -> east
    for i, e in enumerate(ent, 1):
        e["id"] = f"ENT-{i:02d}"; e["floor"] = FLOOR
    out = {"version": 1, "floor": FLOOR, "elevation": elev, "cell_m": CELL, "agent_radius_m": R, "entrances": ent,
           "note": "Geometric candidates: doors with exterior on one side and a real interior region on the other (ground floor only). NOT yet confirmed as emergency exits."}
    (D / "entrances.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"entrances.json: {len(ent)} entrances ({time.time()-t0:.0f}s)")


if __name__ == "__main__":
    main()
