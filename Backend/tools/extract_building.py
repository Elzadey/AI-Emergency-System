import argparse, json, time, pickle, collections, multiprocessing
from pathlib import Path
import numpy as np
import ifcopenshell, ifcopenshell.geom
import ifcopenshell.util.element as E
import trimesh
from shapely.geometry import LineString
from shapely.ops import polygonize, unary_union

ROOT = Path(__file__).resolve().parents[2]
IFC_DEFAULT = ROOT / "Building" / "Agricultural Research Center.ifc"
OUT = ROOT / "Backend" / "data" / "building"
CACHE = OUT / "geometry_cache.pkl"

SKIP = {"IfcOpeningElement", "IfcSpace", "IfcDistributionPort",
        "IfcSite", "IfcBuilding", "IfcBuildingStorey"}
FURN = {"IfcFurnishingElement", "IfcFlowTerminal"}
CUT_HEIGHT = 1.2          # ارتفاع المقطع الأفقي فوق منسوب الطابق
FLOOR_TOL = 0.7           # عنصر قاعدته أقل من منسوب الطابق بـ0.7م يتبع الطابق ده
ROOM_PREFIX = "Standard Space"

COLORS = {
    "IfcWall": (0.90, 0.88, 0.84, 1), "IfcWallStandardCase": (0.90, 0.88, 0.84, 1),
    "IfcSlab": (0.70, 0.70, 0.70, 1), "IfcColumn": (0.75, 0.75, 0.78, 1),
    "IfcDoor": (0.45, 0.30, 0.18, 1), "IfcWindow": (0.55, 0.75, 0.90, 0.35),
    "IfcCurtainWall": (0.55, 0.75, 0.90, 0.35), "IfcPlate": (0.60, 0.80, 0.92, 0.35),
    "IfcMember": (0.35, 0.37, 0.40, 1), "IfcStair": (0.78, 0.76, 0.72, 1),
    "IfcStairFlight": (0.78, 0.76, 0.72, 1), "IfcRamp": (0.78, 0.76, 0.72, 1),
    "IfcRampFlight": (0.78, 0.76, 0.72, 1), "IfcRailing": (0.30, 0.32, 0.35, 1),
    "IfcRoof": (0.55, 0.30, 0.25, 1), "IfcCovering": (0.95, 0.95, 0.95, 1),
    "IfcBuildingElementProxy": (0.80, 0.80, 0.80, 1),
}


def category(el):
    t, n = el.is_a(), (el.Name or "")
    if t == "IfcBuildingElementProxy":
        if n.startswith(ROOM_PREFIX):
            return "room"
        if n.startswith(("M_Trim", "M_Muntin")):
            return "arch"
        return "furniture"
    return "furniture" if t in FURN else "arch"


def extract_geometry(f, include_furniture, max_n):
    prods = []
    for p in f.by_type("IfcProduct"):
        if not p.Representation or p.is_a() in SKIP:
            continue
        if category(p) == "furniture" and not include_furniture:
            continue
        prods.append(p)
    if max_n and len(prods) > max_n:
        prods = prods[:: max(1, len(prods) // max_n)]
    print(f"Elements to process: {len(prods)}", flush=True)

    st = ifcopenshell.geom.settings()
    st.set("use-world-coords", True)
    it = ifcopenshell.geom.iterator(st, f, multiprocessing.cpu_count(), include=prods)
    geo, t_type = {}, collections.defaultdict(float)
    t0 = tp = time.time()
    n = 0
    if it.initialize():
        while True:
            sh = it.get()
            el = f.by_id(sh.id)
            now = time.time()
            t_type[el.is_a()] += now - tp
            tp = now
            try:
                g = sh.geometry
                v = np.array(g.verts, dtype=np.float64).reshape(-1, 3)
                fc = np.array(g.faces, dtype=np.int64).reshape(-1, 3)
                if len(v) and len(fc):
                    geo[el.GlobalId] = (v.astype(np.float32), fc.astype(np.int32))
            except Exception as e:
                print("  skip", el.is_a(), el.GlobalId, e)
            n += 1
            if n % 250 == 0:
                print(f"  ...{n}/{len(prods)}  {now - t0:.0f}s", flush=True)
            if not it.next():
                break
    print(f"Geometry done: {len(geo)} shapes in {time.time() - t0:.0f}s")
    print("Time by type (s):", {k: round(v) for k, v in sorted(t_type.items(), key=lambda x: -x[1])[:8]})
    return geo


def extract_opening_geometry(f):
    """Extract void reference meshes independently; never add them to the building scene."""
    openings = [o for o in f.by_type("IfcOpeningElement") if o.Representation]
    st = ifcopenshell.geom.settings()
    st.set("use-world-coords", True)
    it = ifcopenshell.geom.iterator(st, f, multiprocessing.cpu_count(), include=openings)
    result = {}
    if it.initialize():
        while True:
            sh = it.get()
            try:
                g = sh.geometry
                v = np.asarray(g.verts, dtype=np.float64).reshape((-1, 3))
                fc = np.asarray(g.faces, dtype=np.int32).reshape((-1, 3))
                if len(v) and len(fc): result[sh.guid] = (v, fc)
            except Exception as exc:
                print("  opening geometry unavailable", sh.guid, str(exc))
            if not it.next(): break
    return result


def opening_topology(f, opening_geo, offset):
    """Serialize IFC relationship topology and reference geometry in GLB building coordinates."""
    voids = {r.RelatedOpeningElement.id(): r for r in f.by_type("IfcRelVoidsElement")}
    fills = collections.defaultdict(list)
    for rel in f.by_type("IfcRelFillsElement"):
        fills[rel.RelatingOpeningElement.id()].append(rel.RelatedBuildingElement)
    rows = []
    for opening in f.by_type("IfcOpeningElement"):
        rel = voids.get(opening.id())
        host = rel.RelatingBuildingElement if rel else None
        geometry = opening_geo.get(opening.GlobalId)
        local = None
        try:
            import ifcopenshell.util.shape as shape_util
            local = shape_util.get_bbox(opening)
        except Exception:
            pass
        global_bounds = None
        vertices = None
        if geometry:
            v = geometry[0].astype(float)
            global_bounds = [v.min(0).tolist(), v.max(0).tolist()]
            vertices = np.column_stack((v[:, 0] - offset[0], v[:, 2], -(v[:, 1] - offset[1]))).round(6).tolist()
        rows.append({"global_id": opening.GlobalId, "entity_id": opening.id(),
            "host_wall_global_id": host.GlobalId if host else None, "host_wall_entity_id": host.id() if host else None,
            "filling_elements": [{"global_id": e.GlobalId, "entity_id": e.id(), "ifc_type": e.is_a()} for e in fills.get(opening.id(), [])],
            "placement": opening.ObjectPlacement.id() if opening.ObjectPlacement else None,
            "local_bounding_box": local, "global_bounding_box_ifc_xyz_m": global_bounds,
            "dimensions_m": (np.subtract(global_bounds[1], global_bounds[0]).tolist() if global_bounds else None),
            "reference_geometry_glb_xyz_m": vertices,
            "reference_faces": geometry[1].tolist() if geometry else None,
            "geometry_status": "available" if geometry else "unavailable"})
    return rows


def discover_floors(f):
    rows = []
    for s in f.by_type("IfcBuildingStorey"):
        c = collections.Counter(e.is_a() for e in E.get_decomposition(s))
        solid = c["IfcDoor"] + c["IfcWall"] + c["IfcWallStandardCase"] + c["IfcSlab"]
        rows.append({"guid": s.GlobalId, "ifc_name": s.Name, "elevation": round(float(s.Elevation or 0), 3),
                     "doors": c["IfcDoor"], "solid": solid})
    rows = sorted([r for r in rows if r["elevation"] >= -0.05 and r["solid"] > 0],
                  key=lambda r: r["elevation"])
    floors = []
    for i, r in enumerate(rows):
        lower = float("-inf") if i == 0 else r["elevation"] - FLOOR_TOL
        upper = float("inf") if i == len(rows) - 1 else rows[i + 1]["elevation"] - FLOOR_TOL
        floors.append({"id": f"floor-{i + 1}", "index": i + 1, "name": f"Floor {i + 1}",
                       "ifc_storey": r["ifc_name"], "ifc_guid": r["guid"],
                       "elevation": r["elevation"],
                       "kind": "occupied" if r["doors"] > 0 else "roof_or_technical",
                       "lower": lower, "upper": upper})
    return floors


def floor_of(z, floors):
    idx = 0
    for i, fl in enumerate(floors):
        if z >= fl["lower"]:
            idx = i
    return floors[idx]["id"]


def section(v, fc, z):
    z += 0.0007
    t = v[fc].astype(np.float64)
    d = t[:, :, 2] - z
    sel = (d.min(1) < 0) & (d.max(1) > 0)
    if not sel.any():
        return None
    t, d = t[sel], d[sel]
    P = np.full((len(t), 3, 2), np.nan)
    for k, (i, j) in enumerate(((0, 1), (1, 2), (2, 0))):
        da, db = d[:, i], d[:, j]
        m = (da * db) < 0
        s = np.zeros_like(da)
        s[m] = da[m] / (da[m] - db[m])
        p = t[:, i, :2] + (t[:, j, :2] - t[:, i, :2]) * s[:, None]
        P[m, k] = p[m]
    segs = []
    for row in P:
        pts = [r for r in row if not np.isnan(r[0])]
        if len(pts) == 2:
            a, b = tuple(np.round(pts[0], 4)), tuple(np.round(pts[1], 4))
            if a != b:
                segs.append(LineString([a, b]))
    if not segs:
        return None
    faces = list(polygonize(unary_union(segs)))
    if not faces:
        return None
    return unary_union(faces).buffer(0).simplify(0.005)


def poly_list(g):
    if g is None or g.is_empty:
        return []
    out = []
    for p in (g.geoms if hasattr(g, "geoms") else [g]):
        if p.geom_type != "Polygon" or p.area < 1e-4:
            continue
        rings = [[[round(x, 3), round(y, 3)] for x, y in p.exterior.coords]]
        rings += [[[round(x, 3), round(y, 3)] for x, y in r.coords] for r in p.interiors]
        out.append(rings)
    return out


def host_of(el):
    try:
        for rel in el.FillsVoids:
            for rv in rel.RelatingOpeningElement.VoidsElements:
                return rv.RelatingBuildingElement.GlobalId
    except Exception:
        pass
    return None


def is_external(ps):
    for k, v in ps.items():
        if k.startswith("Pset_") and "IsExternal" in v:
            return v["IsExternal"]
    return None


def build(f, geo, ifc_path, opening_geo=None):
    t0 = time.time()
    floors = discover_floors(f)
    print("\nFloors discovered:")
    for fl in floors:
        print(f"  {fl['id']}: elev={fl['elevation']}  IFC storey={fl['ifc_storey']}  kind={fl['kind']}")

    recs = {}
    for guid, (v, fc) in geo.items():
        el = f.by_guid(guid)
        mn, mx = v.min(0).astype(float), v.max(0).astype(float)
        spanned = [fl["id"] for fl in floors if mx[2] > fl["elevation"] - FLOOR_TOL + 0.05
                   and mn[2] < (fl["upper"] if fl["upper"] != float("inf") else 1e9) - 0.05]
        recs[guid] = {"el": el, "cat": category(el), "min": mn, "max": mx,
                      "floor": floor_of(float(mn[2]), floors), "spanned": spanned}

    arch = [g for g, r in recs.items() if r["cat"] == "arch"]
    centers = np.array([(recs[g]["min"] + recs[g]["max"]) / 2 for g in arch])
    lo, hi = np.percentile(centers[:, :2], 1, axis=0), np.percentile(centers[:, :2], 99, axis=0)
    off = np.array([(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, 0.0])
    print(f"\nOrigin offset removed (x,y): {off[:2].round(2)}")
    print("Robust extent (1-99 pct, m):", (hi - lo).round(1))
    dist = np.linalg.norm(centers[:, :2] - off[:2], axis=1)
    print("Farthest elements from centre:")
    for i in np.argsort(-dist)[:8]:
        r = recs[arch[i]]
        print(f"   {dist[i]:7.1f} m  {r['el'].is_a():24s} {(r['el'].Name or '')[:50]}")

    # ---------- GLB (Z-up IFC -> Y-up glTF: x, z, -y) ----------
    scene, mats = trimesh.Scene(), {}
    for g in arch:
        v, fc = geo[g]
        vv = v.astype(np.float64) - off
        gl = np.column_stack([vv[:, 0], vv[:, 2], -vv[:, 1]])
        t = recs[g]["el"].is_a()
        if t not in mats:
            c = COLORS.get(t, (0.8, 0.8, 0.8, 1))
            mats[t] = trimesh.visual.material.PBRMaterial(
                baseColorFactor=list(c), metallicFactor=0.0, roughnessFactor=0.9,
                alphaMode="BLEND" if c[3] < 1 else "OPAQUE", doubleSided=True)
        m = trimesh.Trimesh(vertices=gl, faces=fc, process=False)
        m.visual = trimesh.visual.TextureVisuals(material=mats[t])
        scene.add_geometry(m, node_name=g, geom_name=g)
    OUT.mkdir(parents=True, exist_ok=True)
    scene.export(str(OUT / "building.glb"))
    print(f"\nbuilding.glb: {(OUT / 'building.glb').stat().st_size / 1e6:.1f} MB, {len(arch)} elements")

    # ---------- Metadata ----------
    elements = []
    for g in arch:
        r, el = recs[g], recs[g]["el"]
        mn, mx = r["min"] - off, r["max"] - off
        mn[2], mx[2] = r["min"][2], r["max"][2]
        rec = {"id": g, "ifc_type": el.is_a(), "name": el.Name, "floor": r["floor"],
               "floors_spanned": r["spanned"], "bbox": [mn.round(3).tolist(), mx.round(3).tolist()],
               "center": ((mn + mx) / 2).round(3).tolist(),
               "is_external": is_external(E.get_psets(el))}
        if el.is_a() in ("IfcDoor", "IfcWindow"):
            rec["host_wall"] = host_of(el)
        elements.append(rec)

    # ---------- 2D plans ----------
    plans = {"cut_height": CUT_HEIGHT, "floors": {}}
    rooms = []
    for fl in floors:
        zc = fl["elevation"] + CUT_HEIGHT
        items = []
        for g, r in recs.items():
            if r["cat"] != "arch" or not (r["min"][2] <= zc <= r["max"][2]):
                continue
            v, fc = geo[g]
            shp = section(v.astype(np.float64) - np.array([off[0], off[1], 0]), fc, zc)
            pl = poly_list(shp)
            if pl:
                items.append({"id": g, "type": r["el"].is_a(), "name": r["el"].Name, "polys": pl})
        fl_rooms = []
        for g, r in recs.items():
            if r["cat"] != "room" or r["floor"] != fl["id"] or not (r["min"][2] <= zc <= r["max"][2]):
                continue
            v, fc = geo[g]
            shp = section(v.astype(np.float64) - np.array([off[0], off[1], 0]), fc, zc)
            pl = poly_list(shp)
            if pl:
                el = r["el"]
                fl_rooms.append({"id": g, "name": el.Name, "long_name": getattr(el, "LongName", None),
                                 "floor": fl["id"], "area_m2": round(shp.area, 2),
                                 "centroid": [round(shp.centroid.x, 3), round(shp.centroid.y, 3)],
                                 "polys": pl, "properties": E.get_psets(el)})
        plans["floors"][fl["id"]] = {"elevation": fl["elevation"], "elements": items, "rooms": fl_rooms}
        rooms += [{k: v for k, v in rm.items() if k != "polys"} for rm in fl_rooms]
        print(f"  {fl['id']}: {len(items)} plan elements, {len(fl_rooms)} rooms")

    for fl in floors:
        fl["lower"] = None if fl["lower"] == float("-inf") else fl["lower"]
        fl["upper"] = None if fl["upper"] == float("inf") else fl["upper"]
    meta = {"source": Path(ifc_path).name, "units": "m",
            "coordinate_system": {"ifc_axes": "Z-up", "glb_axes": "Y-up (x, z, -y)",
                                  "origin_offset_removed": off.round(4).tolist(),
                                  "note": "add offset to x,y to recover original IFC coordinates"},
            "floors": floors, "elements": elements, "rooms": rooms,
            "opening_topology": opening_topology(f, opening_geo or {}, off),
            "counts": dict(collections.Counter(e["ifc_type"] for e in elements))}
    (OUT / "building_metadata.json").write_text(json.dumps(meta, ensure_ascii=False, default=str), encoding="utf-8")
    (OUT / "plans.json").write_text(json.dumps(plans, ensure_ascii=False, default=str,
                                                separators=(",", ":")), encoding="utf-8")
    for n in ("building_metadata.json", "plans.json"):
        print(f"{n}: {(OUT / n).stat().st_size / 1e6:.1f} MB")
    print("\nRoom samples:")
    for rm in rooms[:5]:
        print("  ", rm["name"], rm["floor"], rm["area_m2"], "m2", list(rm["properties"].keys())[:6])
    print(f"Build stage: {time.time() - t0:.0f}s")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("ifc", nargs="?", default=str(IFC_DEFAULT))
    ap.add_argument("--max", type=int, default=0, help="smoke test: limit element count")
    ap.add_argument("--furniture", action="store_true")
    ap.add_argument("--use-cache", action="store_true")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    f = ifcopenshell.open(a.ifc)
    if a.use_cache and CACHE.exists():
        geo = pickle.load(open(CACHE, "rb"))
        print("Loaded geometry cache:", len(geo))
    else:
        geo = extract_geometry(f, a.furniture, a.max)
        if not a.max:
            pickle.dump(geo, open(CACHE, "wb"))
    build(f, geo, a.ifc, extract_opening_geometry(f))


if __name__ == "__main__":
    main()
