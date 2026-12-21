"""Extract the REAL furniture/fixtures of the IFC (chairs, tables, lockers, sinks ...) into
Backend/data/building/furniture.glb  (one node per element, node name = IFC GlobalId, same axes/offset as building.glb)
Backend/data/building/furniture.json (id, name, category, floor, room, bbox, center)
Run order: extract_building.py -> derive_rooms.py -> extract_furniture.py
  python Backend/tools/extract_furniture.py --max 40      # smoke test (~1 min)
  python Backend/tools/extract_furniture.py               # full (slow once, then cached)
  python Backend/tools/extract_furniture.py --use-cache   # rebuild outputs without re-running IFC geometry
"""
import argparse, json, time, pickle, multiprocessing
from pathlib import Path
import numpy as np
import ifcopenshell, ifcopenshell.geom
import trimesh
from shapely.geometry import Polygon, Point

ROOT = Path(__file__).resolve().parents[2]
IFC_DEFAULT = ROOT / "Building" / "Agricultural Research Center.ifc"
OUT = ROOT / "Backend" / "data" / "building"
CACHE = OUT / "furniture_cache.pkl"
KEEP = {"IfcFurnishingElement", "IfcFlowTerminal", "IfcBuildingElementProxy"}
SKIP_NAMES = ("Standard Space", "M_Trim", "M_Muntin", "Spot", "Street_Light")   # parking, window trims, ceiling spots, street lamps
MAX_TRIS = 1200            # per element; heavier pieces are decimated so the browser stays fast
CATS = [  # (category, keywords in lower-case name, colour)
    ("seating", ("chair", "sofa", "banco", "stool", "bench", "silla", "auditorium"), (0.25, 0.42, 0.62)),
    ("table", ("table", "desk", "mesa", "counter"), (0.62, 0.45, 0.28)),
    ("storage", ("locker", "cabinet", "shelf", "module", "wardrobe", "cupboard"), (0.55, 0.60, 0.66)),
    ("sanitary_kitchen", ("sink", "lavabo", "cuba", "fregadero", "chuveiro", "water", "wc", "toilet", "basin"), (0.92, 0.94, 0.96)),
    ("plant", ("flower", "plant", "tree"), (0.25, 0.55, 0.28)),
]


def categorize(name):
    n = (name or "").lower()
    for cat, keys, col in CATS:
        if any(k in n for k in keys):
            return cat, col
    return "equipment", (0.72, 0.72, 0.76)


def extract(f, limit):
    prods = [p for p in f.by_type("IfcProduct") if p.is_a() in KEEP and p.Representation
             and not (p.Name or "").startswith(SKIP_NAMES)]
    if limit:
        prods = prods[:: max(1, len(prods) // limit)][:limit]
    print(f"Furniture elements: {len(prods)}", flush=True)
    st = ifcopenshell.geom.settings(); st.set("use-world-coords", True)
    it = ifcopenshell.geom.iterator(st, f, multiprocessing.cpu_count(), include=prods)
    geo, n, t0 = {}, 0, time.time()
    if it.initialize():
        while True:
            sh = it.get(); el = f.by_id(sh.id)
            try:
                v = np.array(sh.geometry.verts, dtype=np.float64).reshape(-1, 3)
                fc = np.array(sh.geometry.faces, dtype=np.int64).reshape(-1, 3)
                if len(v) and len(fc):
                    geo[el.GlobalId] = (v, fc, el.is_a(), el.Name or "")
            except Exception as e:
                print("  skip", el.GlobalId, e)
            n += 1
            if n % 100 == 0:
                print(f"  ...{n}/{len(prods)}  {time.time() - t0:.0f}s", flush=True)
            if not it.next():
                break
    print(f"Geometry done: {len(geo)} in {time.time() - t0:.0f}s")
    return geo


def build(geo):
    meta = json.loads((OUT / "building_metadata.json").read_text(encoding="utf-8"))
    off = np.array(meta["coordinate_system"]["origin_offset_removed"])
    floors = [f for f in meta["floors"] if f["kind"] == "occupied"]
    rooms_p = OUT / "rooms.json"
    rooms = json.loads(rooms_p.read_text(encoding="utf-8")) if rooms_p.exists() else []
    polys = [(r, Polygon(r["polygon"])) for r in rooms]

    def floor_of(z):
        cur = floors[0]
        for fl in floors:
            if fl["elevation"] - 0.7 <= z:
                cur = fl
        return cur["id"]

    scene, items, mats, simp = trimesh.Scene(), [], {}, 0
    for gid, (v, fc, ifc_type, name) in geo.items():
        cat, col = categorize(name)
        vv = v - off
        m = trimesh.Trimesh(vertices=np.column_stack([vv[:, 0], v[:, 2], -vv[:, 1]]), faces=fc, process=False)
        if len(m.faces) > MAX_TRIS:
            try:
                m = m.simplify_quadric_decimation(face_count=MAX_TRIS); simp += 1
            except Exception:
                pass
        if cat not in mats:
            mats[cat] = trimesh.visual.material.PBRMaterial(baseColorFactor=[*col, 1.0], metallicFactor=0.0, roughnessFactor=0.8, doubleSided=True)
        m.visual = trimesh.visual.TextureVisuals(material=mats[cat])
        scene.add_geometry(m, node_name=gid, geom_name=gid)
        mn, mx = v.min(0) - np.array([off[0], off[1], 0]), v.max(0) - np.array([off[0], off[1], 0])
        c = (mn + mx) / 2; fid = floor_of(float(v[:, 2].min()))
        room = None
        for r, pg in polys:
            if r["floor"] == fid and pg.contains(Point(c[0], c[1])) and (room is None or r["area_m2"] < room["area_m2"]):
                room = r
        items.append({"id": gid, "name": name, "ifc_type": ifc_type, "category": cat, "floor": fid,
                      "room": room["id"] if room else None, "bbox": [mn.round(3).tolist(), mx.round(3).tolist()],
                      "center": c.round(3).tolist()})
    OUT.mkdir(parents=True, exist_ok=True)
    scene.export(str(OUT / "furniture.glb"))
    (OUT / "furniture.json").write_text(json.dumps(items, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    cnt = {}
    for i in items:
        cnt[i["category"]] = cnt.get(i["category"], 0) + 1
    print(f"furniture.glb: {(OUT / 'furniture.glb').stat().st_size / 1e6:.1f} MB | decimated {simp} | in a derived room: "
          f"{sum(1 for i in items if i['room'])}/{len(items)} | {cnt}")


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("ifc", nargs="?", default=str(IFC_DEFAULT))
    ap.add_argument("--max", type=int, default=0); ap.add_argument("--use-cache", action="store_true")
    a = ap.parse_args(); OUT.mkdir(parents=True, exist_ok=True)
    if a.use_cache and CACHE.exists():
        geo = pickle.load(open(CACHE, "rb")); print("Loaded cache:", len(geo))
    else:
        geo = extract(ifcopenshell.open(a.ifc), a.max)
        if not a.max:
            pickle.dump(geo, open(CACHE, "wb"))
    build(geo)


if __name__ == "__main__":
    main()
