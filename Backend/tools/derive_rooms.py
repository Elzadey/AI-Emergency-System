"""Derive rooms + navigation graph from the plan sections extracted from the IFC.

The IFC has no IfcSpace, so rooms are derived geometrically: every enclosed void in the
floor's wall/door/window/column section is a room. Doors are linked to the rooms they touch.
Input : Backend/data/building/{plans.json, building_metadata.json}
Output: Backend/data/building/{rooms.json, navigation.json}
"""
import json, collections
from pathlib import Path
from shapely.geometry import Polygon, Point, mapping
from shapely.ops import unary_union

D = Path(__file__).resolve().parents[1] / "data" / "building"
SOLID = {"IfcWall", "IfcWallStandardCase", "IfcDoor", "IfcWindow", "IfcColumn", "IfcPlate", "IfcMember"}
CLOSE = 0.05          # m, closes hairline gaps between wall pieces
MIN_AREA, MAX_AREA = 2.0, 2000.0
BIG_OPEN = 400.0      # enclosed voids larger than this are flagged as open space (courtyard etc.)


def polys(e):
    for r in e["polys"]:
        p = Polygon(r[0], r[1:])
        yield p if p.is_valid else p.buffer(0)


def ring(p):
    return [[round(x, 3), round(y, 3)] for x, y in p.exterior.coords]


def main():
    plans = json.loads((D / "plans.json").read_text(encoding="utf-8"))
    meta = json.loads((D / "building_metadata.json").read_text(encoding="utf-8"))
    doors_meta = {e["id"]: e for e in meta["elements"] if e["ifc_type"] == "IfcDoor"}
    stairs_meta = [e for e in meta["elements"] if e["ifc_type"] in ("IfcStairFlight", "IfcRampFlight")]
    floors = [f for f in meta["floors"] if f["kind"] == "occupied"]
    rooms_out, doors_out, exits, edges = [], [], [], []

    for fl in floors:
        fid, elev = fl["id"], fl["elevation"]
        els = plans["floors"][fid]["elements"]
        solid = unary_union([q for e in els if e["type"] in SOLID for q in polys(e)]).buffer(CLOSE)
        geoms = solid.geoms if hasattr(solid, "geoms") else [solid]
        rooms = []
        for g in geoms:
            for i in g.interiors:
                h = Polygon(i)
                if MIN_AREA < h.area < MAX_AREA:
                    rooms.append(h.buffer(-CLOSE).buffer(0) if h.buffer(-CLOSE).area > 1 else h)
        rooms.sort(key=lambda p: (round(-p.centroid.y / 5), p.centroid.x))
        recs = []
        for n, p in enumerate(rooms, 1):
            if p.geom_type != "Polygon":
                p = max(p.geoms, key=lambda x: x.area)
            c = p.representative_point()
            recs.append({"id": f"room-{fid[-1]}-{n:03d}", "name": f"Room {fid[-1]}.{n:03d}",
                         "floor": fid, "derived": True,
                         "kind": "open_space" if p.area > BIG_OPEN else "room",
                         "area_m2": round(p.area, 2),
                         "centroid": [round(p.centroid.x, 3), round(p.centroid.y, 3)],
                         "walk_point": [round(c.x, 3), round(c.y, 3), elev],
                         "polygon": ring(p), "doors": [], "_geom": p})
        # doors <-> rooms
        for e in els:
            if e["type"] != "IfcDoor" or e["id"] not in doors_meta:
                continue
            dp = unary_union(list(polys(e)))
            zone = dp.buffer(0.6)
            touched = [r for r in recs if zone.intersects(r["_geom"])]
            free = zone.difference(unary_union([r["_geom"] for r in recs])).difference(solid)
            outside = free.area > 0.25
            c = dp.centroid
            d = {"id": e["id"], "floor": fid, "position": [round(c.x, 3), round(c.y, 3), elev],
                 "rooms": [r["id"] for r in touched],
                 "touches_open_space": bool(outside and touched)}
            doors_out.append(d)
            for r in touched:
                r["doors"].append(e["id"])
            if d["touches_open_space"] and fid == "floor-1":
                exits.append({"id": f"exitcand-{len(exits)+1:03d}", "door": e["id"], "floor": fid,
                              "position": d["position"], "rooms": d["rooms"], "confirmed": False})
            if len(touched) == 1 and outside:
                edges.append({"type": "door", "door": e["id"], "from": touched[0]["id"], "to": f"circulation-{fid}"})
            if len(touched) == 2:
                edges.append({"type": "door", "door": e["id"], "from": touched[0]["id"], "to": touched[1]["id"]})
        for r in recs:
            r.pop("_geom")
        rooms_out += recs
        print(f"{fid}: {len(recs)} rooms, {sum(1 for d in doors_out if d['floor']==fid)} doors")

    # stairs / ramps: flights are half-storey; cluster by XY proximity, then see which floors the cluster spans
    stairs, used = [], set()
    for a in stairs_meta:
        if a["id"] in used:
            continue
        grp, todo = [], [a]
        while todo:
            x = todo.pop(); 
            if x["id"] in used: continue
            used.add(x["id"]); grp.append(x)
            for y in stairs_meta:
                if y["id"] not in used and abs(y["center"][0]-x["center"][0]) < 5 and abs(y["center"][1]-x["center"][1]) < 5:
                    todo.append(y)
        zmin = min(g["bbox"][0][2] for g in grp); zmax = max(g["bbox"][1][2] for g in grp)
        links = [f["id"] for f in floors if zmin - 0.3 <= f["elevation"] <= zmax + 0.3]
        cx = sum(g["center"][0] for g in grp) / len(grp); cy = sum(g["center"][1] for g in grp) / len(grp)
        stairs.append({"id": f"stair-{len(stairs)+1:02d}", "elements": [g["id"] for g in grp],
                       "ifc_types": sorted({g["ifc_type"] for g in grp}),
                       "connects_floors": links if len(links) >= 2 else [], "floors_touched": links,
                       "center": [round(cx, 3), round(cy, 3)], "z_range": [round(zmin, 2), round(zmax, 2)]})
    (D / "rooms.json").write_text(json.dumps(rooms_out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    nav = {"note": "Rooms are derived geometrically (IFC has no IfcSpace). Coordinates are plan coords "
                   "(IFC axes minus origin offset). 3D position = (x, z, -y).",
           "doors": doors_out, "exit_candidates": exits, "stairs": stairs, "edges": edges}
    (D / "navigation.json").write_text(json.dumps(nav, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"rooms={len(rooms_out)} doors={len(doors_out)} exit_candidates={len(exits)} stairs={len(stairs)} (connecting={sum(1 for x in stairs if x["connects_floors"])}) door-edges={len(edges)}")


if __name__ == "__main__":
    main()
