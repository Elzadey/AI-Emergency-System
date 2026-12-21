import sys, json, collections, time, multiprocessing
import numpy as np
import ifcopenshell, ifcopenshell.geom
import ifcopenshell.util.element as E

path = sys.argv[1] if len(sys.argv) > 1 else r"Building/Agricultural Research Center.ifc"
f = ifcopenshell.open(path)

SKIP = {"IfcOpeningElement", "IfcSpace", "IfcDistributionPort"}
products = [p for p in f.by_type("IfcProduct")
            if p.Representation and p.is_a() not in SKIP]
print("Elements with geometry:", len(products))

settings = ifcopenshell.geom.settings()
try:
    settings.set("use-world-coords", True)
except Exception:
    settings.USE_WORLD_COORDS = True

it = ifcopenshell.geom.iterator(settings, f, multiprocessing.cpu_count(), include=products)
rows = []
t0 = time.time()
if it.initialize():
    while True:
        s = it.get()
        try:
            v = np.array(s.geometry.verts).reshape(-1, 3)
            if len(v):
                el = f.by_id(s.id)
                c = E.get_container(el)
                rows.append((el.is_a(), el.GlobalId, el.Name or "",
                             c.Name if c else None,
                             v.min(0).tolist(), v.max(0).tolist()))
        except Exception:
            pass
        if len(rows) % 1000 == 0 and rows:
            print(f"  ...{len(rows)} shapes, {time.time()-t0:.0f}s", flush=True)
        if not it.next():
            break
print("Shapes processed:", len(rows), f"in {time.time()-t0:.0f}s")

allmin = np.min([r[4] for r in rows], axis=0)
allmax = np.max([r[5] for r in rows], axis=0)
print("\nOverall bbox min:", np.round(allmin, 2), " max:", np.round(allmax, 2))
print("Size (x,y,z) m:", np.round(allmax - allmin, 2))

# 1) مستويات الطوابق الحقيقية: ارتفاع سطح البلاطات وقاعدة الجدران
def cluster(vals):
    c = collections.Counter(round(v * 10) / 10 for v in vals)
    return sorted(c.items())
slab_top = [r[5][2] for r in rows if r[0] == "IfcSlab"]
wall_base = [r[4][2] for r in rows if r[0] in ("IfcWall", "IfcWallStandardCase")]
door_base = [r[4][2] for r in rows if r[0] == "IfcDoor"]
print("\nSlab top Z (value, count):", cluster(slab_top))
print("\nWall base Z:", cluster(wall_base))
print("\nDoor base Z:", cluster(door_base))

# 2) حدود Z لكل storey حسب الـIFC
print("\n=== Per storey (container) Z range ===")
by = collections.defaultdict(list)
for r in rows:
    by[r[3]].append(r)
for k, rs in by.items():
    zmin = min(r[4][2] for r in rs); zmax = max(r[5][2] for r in rs)
    print(f"{k}: n={len(rs)}  z=[{zmin:.2f}, {zmax:.2f}]")

# 3) أسماء قد تدل على غرف
print("\n=== Name samples ===")
for t in ("IfcBuildingElementProxy", "IfcFurnishingElement", "IfcCovering",
          "IfcFlowTerminal", "IfcSlab", "IfcStair", "IfcDoor"):
    names = collections.Counter(r[2].split(":")[0] if ":" in r[2] else r[2]
                                for r in rows if r[0] == t)
    print(t, names.most_common(8))

# 4) خصائص نموذجية
print("\n=== Sample psets ===")
for t in ("IfcDoor", "IfcSlab", "IfcWallStandardCase"):
    e = f.by_type(t)[0]
    ps = E.get_psets(e)
    print(t, {k: list(v.keys())[:8] for k, v in ps.items()})

json.dump({"bbox": [allmin.tolist(), allmax.tolist()],
           "slab_top": cluster(slab_top), "wall_base": cluster(wall_base),
           "door_base": cluster(door_base)},
          open("ifc_geometry_report.json", "w"), indent=2)
print("\nSaved ifc_geometry_report.json")