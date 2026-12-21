import sys, json, collections
import ifcopenshell
import ifcopenshell.util.element as E
import ifcopenshell.util.placement as P

path = sys.argv[1] if len(sys.argv) > 1 else r"Building/Agricultural Research Center.ifc"
f = ifcopenshell.open(path)
print("Schema:", f.schema)

# 1) عدد كل نوع عنصر
counts = collections.Counter(e.is_a() for e in f.by_type("IfcProduct"))
print("\n=== Element counts ===")
for k, v in sorted(counts.items(), key=lambda x: -x[1]):
    print(f"{k:35s} {v}")

# 2) الهيكل المكاني
print("\n=== Spatial structure ===")
for site in f.by_type("IfcSite"):
    print("Site:", site.Name)
for b in f.by_type("IfcBuilding"):
    print("Building:", b.Name)

storeys = f.by_type("IfcBuildingStorey")
report = {"schema": f.schema, "counts": dict(counts), "storeys": []}

for s in sorted(storeys, key=lambda x: x.Elevation or 0):
    elems = E.get_decomposition(s)
    by_type = collections.Counter(e.is_a() for e in elems)
    spaces = [e for e in elems if e.is_a("IfcSpace")]
    print(f"\nStorey: {s.Name!r}  Elevation={s.Elevation}  GlobalId={s.GlobalId}")
    print("  contains:", dict(by_type))
    rooms = []
    for sp in spaces:
        try:
            x, y, z = P.get_local_placement(sp.ObjectPlacement)[:3, 3]
        except Exception:
            x = y = z = None
        rooms.append({"id": sp.GlobalId, "name": sp.Name, "long_name": sp.LongName,
                      "pos": [x, y, z]})
        print(f"   Space: {sp.Name!r} / {sp.LongName!r}  at ({x}, {y}, {z})")
    report["storeys"].append({"id": s.GlobalId, "name": s.Name, "elevation": s.Elevation,
                              "contains": dict(by_type), "rooms": rooms})

# 3) الأبواب والسلالم والعلاقات
print("\n=== Doors / Windows / Stairs ===")
for t in ("IfcDoor", "IfcWindow", "IfcStair", "IfcStairFlight", "IfcRamp", "IfcCovering"):
    print(t, len(f.by_type(t)))
print("IfcRelSpaceBoundary:", len(f.by_type("IfcRelSpaceBoundary")))
print("IfcRelFillsElement:", len(f.by_type("IfcRelFillsElement")))
print("IfcRelVoidsElement:", len(f.by_type("IfcRelVoidsElement")))

# 4) الأبعاد التقريبية والوحدات
units = f.by_type("IfcUnitAssignment")
for u in units:
    for x in u.Units:
        if getattr(x, "UnitType", None) == "LENGTHUNIT":
            print("\nLength unit:", x.Name, getattr(x, "Prefix", None))

json.dump(report, open("ifc_report.json", "w", encoding="utf-8"), indent=2, ensure_ascii=False)
print("\nSaved ifc_report.json")