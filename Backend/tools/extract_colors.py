"""Read the REAL surface colours (IfcSurfaceStyle) of every element straight from the IFC (no geometry needed, ~seconds).
Output: Backend/data/building/colors.json   {GlobalId: [r, g, b, opacity]}   (0..1, sRGB as stored in the IFC)
The viewer uses these for doors / windows / railings / stairs / furniture etc. and always lifts colours that are too dark,
so the model matches the light SketchUp-style look of your reference images.
  python Backend/tools/extract_colors.py                 # default IFC: Building/Agricultural Research Center.ifc
  python Backend/tools/extract_colors.py path/to/file.ifc
"""
import json, sys
from pathlib import Path
import ifcopenshell

ROOT = Path(__file__).resolve().parents[2]
IFC = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "Building" / "Agricultural Research Center.ifc"
OUT = ROOT / "Backend" / "data" / "building" / "colors.json"


def style_rgba(surface_style):
    for s in getattr(surface_style, "Styles", None) or []:
        if s.is_a("IfcSurfaceStyleRendering") or s.is_a("IfcSurfaceStyleShading"):
            c = s.SurfaceColour
            if c is None:
                continue
            tr = getattr(s, "Transparency", None) or 0.0
            return [round(c.Red, 3), round(c.Green, 3), round(c.Blue, 3), round(1.0 - float(tr), 3)]
    return None


def styles_of_item(item):
    for si in getattr(item, "StyledByItem", None) or []:
        for st in si.Styles or []:
            if st.is_a("IfcPresentationStyleAssignment"):
                for x in st.Styles or []:
                    if x.is_a("IfcSurfaceStyle"):
                        yield x
            elif st.is_a("IfcSurfaceStyle"):
                yield st


def walk_items(rep, depth=0):
    if rep is None or depth > 3:
        return
    for it in getattr(rep, "Items", None) or []:
        yield it
        if it.is_a("IfcMappedItem"):
            yield from walk_items(it.MappingSource.MappedRepresentation, depth + 1)
        if it.is_a("IfcBooleanResult"):
            for op in (it.FirstOperand, it.SecondOperand):
                if op is not None:
                    yield op


def material_style(prod):
    try:
        import ifcopenshell.util.element as ue
        m = ue.get_material(prod)
    except Exception:
        return None
    if m is None:
        return None
    mats = []
    if m.is_a("IfcMaterial"):
        mats = [m]
    elif m.is_a("IfcMaterialLayerSet"):
        mats = [l.Material for l in m.MaterialLayers if l.Material]
    elif m.is_a("IfcMaterialLayerSetUsage"):
        mats = [l.Material for l in m.ForLayerSet.MaterialLayers if l.Material]
    elif m.is_a("IfcMaterialConstituentSet"):
        mats = [c.Material for c in m.MaterialConstituents if c.Material]
    for mat in mats:
        for rep in getattr(mat, "HasRepresentation", None) or []:
            for r in rep.Representations or []:
                for it in r.Items or []:
                    for st in styles_of_item(it):
                        rgba = style_rgba(st)
                        if rgba:
                            return rgba
    return None


def main():
    f = ifcopenshell.open(str(IFC))
    out, nostyle = {}, 0
    for p in f.by_type("IfcProduct"):
        if not p.Representation:
            continue
        rgba = None
        for rep in p.Representation.Representations or []:
            for it in walk_items(rep):
                for st in styles_of_item(it):
                    rgba = style_rgba(st)
                    if rgba:
                        break
                if rgba:
                    break
            if rgba:
                break
        rgba = rgba or material_style(p)
        if rgba:
            out[p.GlobalId] = rgba
        else:
            nostyle += 1
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")
    print(f"colors.json: {len(out)} elements with a colour, {nostyle} without  -> {OUT}")


if __name__ == "__main__":
    main()
