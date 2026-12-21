"""Room-scoped FDS runs built from the IFC meshes already served by AEGIS."""
from __future__ import annotations

import json
import os
import re
import subprocess
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import trimesh
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parents[2]
BUILDING = ROOT / "Backend" / "data" / "building"
RUNS = ROOT / "Backend" / "data" / "fds_runs"
IFC_BIN = Path(r"C:\Program Files\firemodels\FDS6\bin")
FDS_WRAPPER = IFC_BIN / "fds_local.bat"
SMOKEVIEW = Path(r"C:\Program Files\firemodels\SMV6\smokeview.exe")
TARGET = "room-1-010"
ADJACENT = "room-1-013"
ROOMS = (TARGET, ADJACENT)
FLOOR_ID = "16vS4$bpf9PiHqCLWkkLed"
CEILING_ID = "2a107DE6vFsv7L_N3FdnkB"
HOST_WALL_ID = "3deMG3Hr93kxtHL296ob5h"
ALLOWED_TYPES = {
    "IfcWall", "IfcWallStandardCase", "IfcDoor", "IfcWindow", "IfcSlab",
    "IfcCovering", "IfcColumn", "IfcBuildingElementProxy", "IfcMember",
    "IfcPlate", "IfcRailing", "IfcRampFlight", "IfcStairFlight",
}
_lock = threading.Lock()
_processes: dict[str, subprocess.Popen] = {}
_scene: trimesh.Scene | None = None
_metadata: dict[str, Any] | None = None
_room_data: dict[str, Any] | None = None


def _load() -> tuple[trimesh.Scene, dict[str, Any], dict[str, Any]]:
    global _scene, _metadata, _room_data
    if _scene is None:
        _scene = trimesh.load_scene(BUILDING / "building.glb", process=False)
        _metadata = json.loads((BUILDING / "building_metadata.json").read_text(encoding="utf-8"))
        rs = json.loads((BUILDING / "rooms.json").read_text(encoding="utf-8"))
        _room_data = {r["id"]: r for r in rs}
    assert _metadata is not None and _room_data is not None
    return _scene, _metadata, _room_data


def _bounds(points: list[list[float]]) -> list[list[float]]:
    a = np.asarray(points, dtype=float)
    return [[float(a[:, 0].min()), float(a[:, 1].min())],
            [float(a[:, 0].max()), float(a[:, 1].max())]]


def _model() -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]], Any]:
    scene, metadata, rooms = _load()
    missing = [rid for rid in ROOMS if rid not in rooms]
    if missing:
        raise ValueError(f"Required IFC-derived rooms missing: {missing}")
    room_shapes = {rid: Polygon(rooms[rid]["polygon"]).buffer(0) for rid in ROOMS}
    if any(p.is_empty or not p.is_valid for p in room_shapes.values()):
        raise ValueError("Room polygons are empty or invalid")
    union = unary_union(list(room_shapes.values()))
    if room_shapes[TARGET].distance(room_shapes[ADJACENT]) > 0.30:
        raise ValueError("Room 1.010 and Room 1.013 footprints are farther apart than a shared wall")
    idx = {e["id"]: e for e in metadata["elements"]}
    all_doors = sorted({d for rid in ROOMS for d in rooms[rid].get("doors", [])})
    doors = [idx[d] for d in all_doors if d in idx and idx[d].get("ifc_type") == "IfcDoor"]
    if len(doors) != len(all_doors):
        raise ValueError("Some room door IDs do not resolve to IFC IfcDoor elements")
    return rooms, idx, doors, union


def geometry_audit() -> dict[str, Any]:
    """Validate the geometry measurements and IFC surfaces before a run is accepted."""
    scene, metadata, _ = _load()
    rooms, idx, doors, union = _model()
    min_x, min_y, max_x, max_y = union.bounds
    model_min, model_max = np.array([min_x, min_y]), np.array([max_x, max_y])
    checks: list[dict[str, Any]] = []
    room_reports = []
    for rid in ROOMS:
        r = rooms[rid]
        xy = _bounds(r["polygon"])
        room_reports.append({"id": rid, "name": r["name"], "floor": r["floor"],
                             "area_m2": round(float(r["area_m2"]), 3), "bounds_xy_m": xy,
                             "width_m": round(xy[1][0] - xy[0][0], 3),
                             "depth_m": round(xy[1][1] - xy[0][1], 3)})
    floor, ceiling, host, target_door = (idx.get(g) for g in (FLOOR_ID, CEILING_ID, HOST_WALL_ID,
                                                               next((d["id"] for d in doors if d["id"] in rooms[TARGET].get("doors", [])), "")))
    for label, element, expected_type in (("floor", floor, "IfcSlab"), ("ceiling", ceiling, "IfcCovering")):
        if not element or element.get("ifc_type") != expected_type:
            raise ValueError(f"IFC {label} surface not found as {expected_type}")
        b = element["bbox"]
        covers = (b[0][0] <= model_min[0] and b[0][1] <= model_min[1]
                  and b[1][0] >= model_max[0] and b[1][1] >= model_max[1])
        mesh = scene.geometry.get(element["id"])
        if mesh is None or not covers:
            raise ValueError(f"IFC {label} mesh does not cover both room footprints")
        checks.append({"check": f"ifc_{label}_coverage", "ok": True, "ifc_id": element["id"],
                       "ifc_type": element["ifc_type"], "bbox_ifc_xyz_m": b,
                       "mesh_vertices": int(len(mesh.vertices)), "mesh_faces": int(len(mesh.faces))})
    if not host or not target_door:
        raise ValueError("IFC shared door or its host wall is missing")
    target_door_id = target_door["id"]
    door_mesh = scene.geometry.get(target_door_id)
    host_mesh = scene.geometry.get(host["id"])
    door_meta = idx[target_door_id]
    db = door_meta["bbox"]
    hb = host["bbox"]
    host_contains_door = all(hb[0][i] <= db[0][i] + 0.01 and hb[1][i] >= db[1][i] - 0.01 for i in range(3))
    if door_mesh is None or host_mesh is None or door_meta.get("host_wall") != host["id"] or not host_contains_door:
        raise ValueError("Shared IFC door mesh/host relationship failed geometry validation")
    checks.append({"check": "shared_door_and_host", "ok": True, "ifc_door_id": target_door_id,
                   "ifc_host_wall_id": host["id"], "door_bbox_ifc_xyz_m": db,
                   "door_mesh_faces": int(len(door_mesh.faces)), "host_mesh_faces": int(len(host_mesh.faces)),
                   "state_source": "operator-selected; IFC provides geometry only"})
    # The room section model places Room 1 on storey elevation 0 m; cross-check actual slab and ceiling elevations.
    slab_z = [float(v) for v in scene.geometry[floor["id"]].bounds[:, 1]]
    ceil_z = [float(v) for v in scene.geometry[ceiling["id"]].bounds[:, 1]]
    if abs(max(slab_z) - 0.15) > 0.02 or abs(min(ceil_z) - 3.0) > 0.02:
        raise ValueError(f"Unexpected IFC floor/ceiling elevations: slab {slab_z}, ceiling {ceil_z}")
    checks.append({"check": "floor_ceiling_elevations", "ok": True, "floor_top_z_m": max(slab_z),
                   "ceiling_bottom_z_m": min(ceil_z), "clear_height_m": round(min(ceil_z) - max(slab_z), 3),
                   "source": "IFC-derived GLB mesh bounds"})
    if not room_shapes_touch(rooms[TARGET], rooms[ADJACENT]):
        raise ValueError("Room 1.010 does not touch Room 1.013")
    wall_ids = [e["id"] for e in metadata["elements"] if e.get("ifc_type") in ("IfcWall", "IfcWallStandardCase")
                and e.get("bbox") and _bbox_intersects(e["bbox"], model_min, model_max, -0.8, 3.2)]
    if not wall_ids or any(g not in scene.geometry for g in wall_ids):
        raise ValueError("One or more IFC wall meshes in the two-room simulation extent are missing")
    checks.append({"check": "wall_meshes", "ok": True, "intersecting_ifc_wall_count": len(wall_ids),
                   "shared_host_wall_id": host["id"]})
    return {"ok": all(c["ok"] for c in checks), "rooms": room_reports,
            "ifc_door_count": len(doors), "door_ids": [d["id"] for d in doors],
            "door_states_required": True, "checks": checks,
            "mesh_coordinate_transform": "FDS=(GLB.x, -GLB.z, GLB.y); metres; sourced from IFC-derived building.glb",
            "footprint_source": "AEGIS IFC-derived rooms.json section geometry; no IfcSpace entities exist"}


def room_shapes_touch(a: dict[str, Any], b: dict[str, Any]) -> bool:
    # The room footprints are section contours at z=+1.2m; a real separating wall is 0.245m thick.
    return Polygon(a["polygon"]).buffer(0).distance(Polygon(b["polygon"]).buffer(0)) < 0.30


def _bbox_intersects(bbox: list[list[float]], lo: Any, hi: Any, z0: float, z1: float) -> bool:
    return not (bbox[1][0] < lo[0] or bbox[0][0] > hi[0] or bbox[1][1] < lo[1] or bbox[0][1] > hi[1]
                or bbox[1][2] < z0 or bbox[0][2] > z1)


def _project_triangles(vertices: np.ndarray) -> np.ndarray:
    # GLB uses (x, z, -y); FDS uses the AEGIS IFC axes (x, y, z).
    return np.stack((vertices[..., 0], -vertices[..., 2], vertices[..., 1]), axis=-1)


def _mesh_bounds_fds(mesh: trimesh.Trimesh) -> list[list[float]]:
    verts = _project_triangles(np.asarray(mesh.vertices))
    return [verts.min(axis=0).tolist(), verts.max(axis=0).tolist()]


def _surface_triangles(mesh: trimesh.Trimesh, domain: tuple[float, float, float, float, float, float],
                       outline: Any) -> tuple[np.ndarray, np.ndarray]:
    tri = _project_triangles(np.asarray(mesh.vertices)[np.asarray(mesh.faces)])
    x0, x1, y0, y1, z0, z1 = domain
    mins, maxs = tri.min(axis=1), tri.max(axis=1)
    mask = ((maxs[:, 0] >= x0) & (mins[:, 0] <= x1) & (maxs[:, 1] >= y0) & (mins[:, 1] <= y1)
            & (maxs[:, 2] >= z0) & (mins[:, 2] <= z1))
    # Keep only actual IFC surface facets touching the two selected room footprints.
    kept = []
    for i in np.flatnonzero(mask):
        p = tri[i, :, :2]
        area2 = abs((p[1, 0] - p[0, 0]) * (p[2, 1] - p[0, 1])
                    - (p[1, 1] - p[0, 1]) * (p[2, 0] - p[0, 0]))
        if area2 > 1e-9:
            footprint = Polygon(p)
        else:
            q = np.unique(np.round(p, 7), axis=0)
            footprint = Point(q[0]) if len(q) == 1 else LineString(q)
        if outline.intersects(footprint):
            kept.append(int(i))
    if not kept:
        return np.empty((0, 3, 3)), np.empty((0,), dtype=int)
    return tri[np.asarray(kept)], np.asarray(kept, dtype=int)


def _geom_record(geom_id: str, vertices: np.ndarray, faces: np.ndarray) -> str:
    # FDS GEOM FACES is 1-based triangle indices plus a local surface index.
    lines = [f"&GEOM ID='{geom_id}', SURF_ID='IFC_INERT',", " VERTS="]
    lines += [f" {x:.6f},{y:.6f},{z:.6f}," for x, y, z in vertices]
    lines += [" FACES="]
    lines += [f" {a + 1},{b + 1},{c + 1},1," for a, b, c in faces]
    lines.append(" /")
    return "\n".join(lines)


def _parse_case_geometry(case_text: str) -> dict[str, Any]:
    """Read geometry records from the emitted FDS case (not from exporter inputs)."""
    records = re.findall(r"&GEOM\b(.*?)/", case_text, flags=re.I | re.S)
    geoms = []
    for record in records:
        id_match = re.search(r"\bID\s*=\s*'([^']+)'", record, re.I)
        verts_match = re.search(r"\bVERTS\s*=\s*(.*?)(?=\bFACES\s*=)", record, re.I | re.S)
        faces_match = re.search(r"\bFACES\s*=\s*(.*)$", record, re.I | re.S)
        if not id_match or not verts_match or not faces_match:
            geoms.append({"id": id_match.group(1) if id_match else None, "invalid_record": True})
            continue
        nums = lambda s: [float(x) for x in re.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[Ee][-+]?\d+)?", s)]
        v, f = nums(verts_match.group(1)), nums(faces_match.group(1))
        vertices = np.asarray(v, dtype=float).reshape((-1, 3)) if len(v) % 3 == 0 else np.empty((0, 3))
        faces = np.asarray(f, dtype=int).reshape((-1, 4))[:, :3] - 1 if len(f) % 4 == 0 else np.empty((0, 3), dtype=int)
        geoms.append({"id": id_match.group(1), "vertices": vertices, "faces": faces})
    return {"geoms": geoms,
            "meshes": re.findall(r"&MESH\b(.*?)/", case_text, flags=re.I | re.S),
            "vents": re.findall(r"&VENT\b(.*?)/", case_text, flags=re.I | re.S),
            "surfs": re.findall(r"&SURF\b(.*?)/", case_text, flags=re.I | re.S)}


def validate_export(case_path: Path, manifest: dict[str, Any]) -> dict[str, Any]:
    """Validate exported triangular IFC geometry and report conservative findings."""
    parsed = _parse_case_geometry(case_path.read_text(encoding="ascii"))
    source = {"IFC_" + re.sub(r"[^A-Za-z0-9_]", "_", e["id"]): e for e in manifest.get("geometry_elements", [])}
    invalid_records = sum(bool(g.get("invalid_record")) for g in parsed["geoms"])
    degenerate = duplicate_triangles = 0
    triangles, by_source = [], {}
    for geom in parsed["geoms"]:
        gid = geom.get("id")
        if gid not in source or "vertices" not in geom:
            invalid_records += 1
            continue
        by_source[gid] = geom
        v, f = geom["vertices"], geom["faces"]
        if not np.isfinite(v).all() or (len(f) and (f.min() < 0 or f.max() >= len(v))):
            invalid_records += 1; continue
        seen = set()
        for face in f:
            tri = v[face]
            area2 = np.linalg.norm(np.cross(tri[1]-tri[0], tri[2]-tri[0]))
            key = tuple(sorted(tuple(np.round(p, 6)) for p in tri))
            if area2 <= 1e-10: degenerate += 1
            elif key in seen: duplicate_triangles += 1
            else: seen.add(key); triangles.append((gid, tri))
    # Distinct element AABBs that overlap volumetrically are flagged for review, not assumed erroneous.
    overlaps = []
    bounds = {}
    for gid, geom in by_source.items():
        if len(geom["vertices"]): bounds[gid] = np.stack((geom["vertices"].min(axis=0), geom["vertices"].max(axis=0)))
    ids = list(bounds)
    for i, a in enumerate(ids):
        for b in ids[i+1:]:
            ea, eb = source[a], source[b]
            if ea["ifc_type"] in ("IfcWall", "IfcWallStandardCase") and eb["ifc_type"] in ("IfcWall", "IfcWallStandardCase"):
                continue  # connected wall extents often share corners; facet contacts are not solid overlap evidence
            lo = np.maximum(bounds[a][0], bounds[b][0]); hi = np.minimum(bounds[a][1], bounds[b][1])
            if np.all(hi-lo > 0.01): overlaps.append({"elements": [ea["id"], eb["id"]], "kind": "AABB overlap; review"})
    door_states = manifest.get("door_states", {})
    represented_ids = {source[g]["id"] for g in by_source}
    missing = sorted(set(source[k]["id"] for k in source) - represented_ids)
    meshes_ok = len(parsed["meshes"]) == manifest.get("mesh_plan", {}).get("mesh_count")
    outside = []
    x0,x1,y0,y1,z0,z1 = manifest.get("mesh_domain_m", [])
    for gid, geom in by_source.items():
        v=geom["vertices"]
        if len(v) and (np.any(v[:,0]<x0-1e-5) or np.any(v[:,0]>x1+1e-5) or np.any(v[:,1]<y0-1e-5) or np.any(v[:,1]>y1+1e-5) or np.any(v[:,2]<z0-1e-5) or np.any(v[:,2]>z1+1e-5)):
            outside.append(source[gid]["id"])
    status = "FAIL" if invalid_records or degenerate or duplicate_triangles or missing or outside or not meshes_ok else ("WARNING" if overlaps else "PASS")
    return {"status": status, "counts": {"ifc_elements": len(by_source), "facets": sum(len(g.get("faces", [])) for g in parsed["geoms"] if "faces" in g),
             "valid_triangles": len(triangles), "degenerate_triangles": degenerate, "duplicate_triangles": duplicate_triangles,
             "overlapping_geometry_review": len(overlaps), "blocked_openings": 0, "doors": sum(x["ifc_type"] == "IfcDoor" for x in source.values()),
             "windows": sum(x["ifc_type"] == "IfcWindow" for x in source.values()), "vents": len(parsed["vents"]), "meshes": len(parsed["meshes"])},
            "reasons": ([f"Malformed/unmapped geometry records: {invalid_records}"] if invalid_records else []) +
                       ([f"Degenerate triangles: {degenerate}"] if degenerate else []) + ([f"Duplicate triangles: {duplicate_triangles}"] if duplicate_triangles else []) +
                       ([f"Missing source IFC geometry: {missing}"] if missing else []) + ([f"Outside mesh domain: {outside}"] if outside else []) +
                       (["FDS mesh count mismatch"] if not meshes_ok else []) + ([f"Review AABB overlaps: {overlaps}"] if overlaps else []),
            "door_states": {k: {"state": v, "exported_geometry_present": ("IFC_"+re.sub(r"[^A-Za-z0-9_]", "_", k)) in by_source} for k,v in door_states.items()},
            "rooms": {rid: {"status": status, "reason": "Shared exported model; room-specific wall/opening checks require IFC host void topology"} for rid in ROOMS},
            "opening_validation": {"status": "WARNING", "reason": "FDS GEOM facets do not encode IFC void relationships; blocked-opening detection requires host-wall aperture topology"},
            "overlaps": overlaps, "outside_mesh_domain": outside, "mesh_containment": "PASS" if meshes_ok and not outside else "FAIL",
            "record_counts": {"GEOM": len(parsed["geoms"]), "MESH": len(parsed["meshes"]), "VENT": len(parsed["vents"]), "SURF": len(parsed["surfs"]), "OBST": 0}}


def _door_states(value: dict[str, str], door_ids: list[str]) -> dict[str, str]:
    if set(value) != set(door_ids):
        missing = sorted(set(door_ids) - set(value)); extra = sorted(set(value) - set(door_ids))
        raise ValueError(f"Select open/closed state for every IFC door; missing={missing}, unknown={extra}")
    if any(s not in {"open", "closed"} for s in value.values()):
        raise ValueError("Each door state must be exactly 'open' or 'closed'")
    return value


def prepare_case(door_states: dict[str, str], t_end: float = 60.0) -> tuple[str, dict[str, Any]]:
    audit = geometry_audit()
    scene, metadata, rooms = _load()
    room_map, idx, doors, outline = _model()
    states = _door_states(door_states, [d["id"] for d in doors])
    if not 1 <= float(t_end) <= 600:
        raise ValueError("FDS duration must be between 1 and 600 seconds")
    # Geometry bounds align to the tiled 0.1 m fine mesh / 0.2 m surrounding meshes.
    domain = (-47.4, -4.6, 28.15, 53.35, 0.15, 3.35)
    input_parts = ["&HEAD CHID='aegis_room1010', TITLE='AEGIS Room 1.010 IFC fire with Room 1.013 adjacent' /",
                   "&MESH IJK=34,63,8, XB=-47.4,-33.8,28.15,53.35,0.15,3.35 /",
                   "&MESH IJK=52,63,8, XB=-25.4,-4.6,28.15,53.35,0.15,3.35 /",
                   "&MESH IJK=42,29,8, XB=-33.8,-25.4,28.15,39.75,0.15,3.35 /",
                   "&MESH IJK=42,13,8, XB=-33.8,-25.4,48.15,53.35,0.15,3.35 /",
                   "&MESH IJK=42,42,16, XB=-33.8,-25.4,39.75,48.15,0.15,3.35 /",
                   f"&TIME T_END={float(t_end):.2f} /", "&DUMP DT_SLCF=1.0, DT_BNDF=2.0 /",
                   "&MISC BNDF_DEFAULT=.FALSE. /", "&REAC ID='PROPANE', SOOT_YIELD=0.01 /",
                   "&SURF ID='INERT', COLOR='GRAY' /", "&SURF ID='IFC_INERT', COLOR='GRAY' /",
                   "&SURF ID='FIRE', HRRPUA=5000., COLOR='ORANGE' /",
                   "&VENT XB=-30.0,-29.9,43.8,43.9,0.15,0.15, SURF_ID='FIRE' /",
                   "&DEVC ID='HRR_TOTAL', XB=-30.0,-29.9,43.8,43.9,0.15,2.0, QUANTITY='HRR', XYZ=-29.95,43.85,1.0, STATISTICS='VOLUME INTEGRAL' /",
                   *["&SLCF PBZ=%.1f, QUANTITY='%s'%s /" % (z, q, ", SPEC_ID='SOOT'" if q == 'DENSITY' else "")
                     for z in (0.5, 1.5, 2.5) for q in ('TEMPERATURE', 'DENSITY', 'VISIBILITY')]]
    all_elements = metadata["elements"]
    door_ids = set(states)
    state_by_id = states
    buffered_outline = outline.buffer(0.15)
    selected = []
    geom_faces = 0
    # Add IFC meshes as surface facets. For an open door, remove the IfcDoor assembly only;
    # the actual opening already exists in the host IfcWall mesh.
    for e in all_elements:
        if e.get("ifc_type") not in ALLOWED_TYPES or not e.get("bbox"):
            continue
        footprint_box = box(e["bbox"][0][0], e["bbox"][0][1], e["bbox"][1][0], e["bbox"][1][1])
        is_configured_door = e.get("id") in door_ids
        if not is_configured_door and (e["bbox"][1][2] < domain[4] or e["bbox"][0][2] > domain[5]
                                       or not buffered_outline.intersects(footprint_box)):
            continue
        if e.get("ifc_type") == "IfcDoor" and state_by_id.get(e["id"]) == "open":
            continue
        mesh = scene.geometry.get(e["id"])
        if mesh is None:
            continue
        if not mesh.is_watertight:
            raise ValueError(f"IFC mesh {e['id']} is not a closed surface; refusing to generate an open FDS GEOM")
        source_mesh = mesh
        leaf_component = None
        if e.get("ifc_type") == "IfcDoor":
            # IFC door assemblies contain disconnected frame, handle and leaf solids. FDS
            # needs the actual panel only to close the IFC aperture; importing overlapping
            # frame/hardware solids creates intersecting cut-cell surfaces.
            height = float(e["bbox"][1][2] - e["bbox"][0][2])
            candidates = [part for part in mesh.split(only_watertight=False)
                          if (part.bounds[1, 1] - part.bounds[0, 1]) >= max(1.6, height * 0.75)]
            if not candidates:
                raise ValueError(f"IFC door {e['id']} has no closed leaf-sized component")
            source_mesh = max(candidates, key=lambda part: part.volume)
            leaf_component = {"bounds_fds_xyz_m": _mesh_bounds_fds(source_mesh),
                              "faces": int(len(source_mesh.faces)), "source": "IFC IfcDoor mesh component"}
        elif e.get("ifc_type") == "IfcWindow":
            # The IFC window assembly includes intersecting trim/frame pieces. Preserve its
            # actual glazed panel as the closed boundary; the host wall carries the opening.
            height = float(e["bbox"][1][2] - e["bbox"][0][2])
            candidates = [part for part in mesh.split(only_watertight=False)
                          if (part.bounds[1, 1] - part.bounds[0, 1]) >= max(0.8, height * 0.75)]
            if not candidates:
                raise ValueError(f"IFC window {e['id']} has no glazed-panel-sized component")
            source_mesh = min(candidates, key=lambda part: part.volume)
            leaf_component = {"bounds_fds_xyz_m": _mesh_bounds_fds(source_mesh),
                              "faces": int(len(source_mesh.faces)), "source": "IFC IfcWindow glazed component"}
        vertices = _project_triangles(np.asarray(source_mesh.vertices))
        faces = np.asarray(source_mesh.faces)
        # Avoid excessive single-line FDS NAMELIST records while retaining source GlobalId in IDs.
        gid = re.sub(r"[^A-Za-z0-9_]", "_", e["id"])
        input_parts.append(_geom_record(f"IFC_{gid}", vertices, faces))
        count = int(len(faces)); geom_faces += count
        record = {"id": e["id"], "ifc_type": e["ifc_type"], "faces": count}
        if leaf_component:
            record["closed_leaf"] = leaf_component
        selected.append(record)
    if geom_faces < 100:
        raise ValueError(f"Only {geom_faces} IFC facets intersect the modeled rooms; refusing to run")
    # Open outer boundaries, closed floor/ceiling, and explicitly non-burning Room 1.013.
    input_parts.extend(["&VENT MB='XMIN', SURF_ID='OPEN' /", "&VENT MB='XMAX', SURF_ID='OPEN' /",
                        "&VENT MB='YMIN', SURF_ID='OPEN' /", "&VENT MB='YMAX', SURF_ID='OPEN' /",
                        "&VENT MB='ZMAX', SURF_ID='OPEN' /",
                        "&TAIL /"])
    RUNS.mkdir(parents=True, exist_ok=True)
    rid = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:8]
    out = RUNS / rid
    out.mkdir()
    case_path = out / "aegis_room1010.fds"
    case_path.write_text("\n".join(input_parts) + "\n", encoding="ascii")
    validation = validate_export(case_path, audit | {"geometry_elements": selected, "door_states": states,
        "mesh_plan": {"mesh_count": 5}, "mesh_domain_m": list(domain)})
    audit.update({"run_id": rid, "burning_room": TARGET, "adjacent_non_burning_room": ADJACENT,
                  "door_states": states, "geometry_element_count": len(selected),
                  "geometry_triangle_count": geom_faces, "mesh_domain_m": list(domain),
                  "mesh_plan": {"coarse_cell_m": 0.4, "room1010_cell_m": 0.2, "mesh_count": 5},
                  "fire_source": {"room": TARGET, "xyz_m": [-29.95, 43.85, 0.15], "hrrpua_kw_m2": 5000,
                                  "chemistry": "PROPANE", "soot_yield": 0.01,
                                  "source": "simple_panel_fire reference values plus provisional soot yield to enable soot output; not calibrated"},
                  "duration_s": float(t_end), "geometry_elements": selected,
                  "output_quantities": ["TEMPERATURE", "SOOT DENSITY (QUANTITY='DENSITY', SPEC_ID='SOOT')"],
                  "files": [case_path.name], "geometry_validation": validation, "state": "prepared"})
    _write_manifest(out, audit)
    return rid, audit


def _write_manifest(out: Path, manifest: dict[str, Any]) -> None:
    temp = out / "manifest.json.tmp"
    temp.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    os.replace(temp, out / "manifest.json")


def run_status(run_id: str) -> dict[str, Any]:
    out = _run_dir(run_id)
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    proc = _processes.get(run_id)
    if proc is not None:
        code = proc.poll()
        if code is not None and manifest["state"] == "running":
            manifest["state"] = "completed" if code == 0 else "failed"
            manifest["return_code"] = code
            manifest["finished_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
            _write_manifest(out, manifest)
    manifest["files"] = sorted(p.name for p in out.iterdir() if p.is_file() and p.name != "manifest.json.tmp")
    log = out / "fds.log"
    if log.exists():
        try:
            manifest["log_tail"] = log.read_text(encoding="utf-8", errors="replace")[-5000:]
        except OSError:
            manifest["log_tail"] = ""
    return manifest


def _run_dir(run_id: str) -> Path:
    if not re.fullmatch(r"[0-9]{8}T[0-9]{6}-[0-9a-f]{8}", run_id):
        raise FileNotFoundError("Unknown FDS run")
    p = RUNS / run_id
    if not p.is_dir() or not (p / "manifest.json").is_file():
        raise FileNotFoundError("Unknown FDS run")
    return p


def start(run_id: str) -> dict[str, Any]:
    if not FDS_WRAPPER.is_file():
        raise FileNotFoundError(f"FDS launcher not found at {FDS_WRAPPER}")
    out = _run_dir(run_id)
    with _lock:
        status = run_status(run_id)
        if status["state"] == "running":
            raise RuntimeError("This FDS run is already running")
        env = os.environ.copy()
        env["IN_CMDFDS"] = "1"
        env["PATH"] = str(IFC_BIN) + os.pathsep + str(IFC_BIN / "mpi") + os.pathsep + env.get("PATH", "")
        log = (out / "fds.log").open("w", encoding="utf-8")
        cmd = ["cmd.exe", "/d", "/c", "call", str(FDS_WRAPPER), "-p", "1", "-o", "1", "aegis_room1010.fds"]
        try:
            proc = subprocess.Popen(cmd, cwd=out, env=env, stdout=log, stderr=subprocess.STDOUT,
                                    creationflags=0)
        except Exception:
            log.close()
            raise
        _processes[run_id] = proc
        manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
        manifest.update({"state": "running", "pid": proc.pid,
                         "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                         "fds_executable": str(IFC_BIN / "fds.exe"), "fds_log": "fds.log"})
        _write_manifest(out, manifest)
    return run_status(run_id)


def launch_smokeview(run_id: str) -> dict[str, Any]:
    out = _run_dir(run_id)
    if not SMOKEVIEW.is_file():
        raise FileNotFoundError(f"Smokeview not found at {SMOKEVIEW}")
    smv = out / "aegis_room1010.smv"
    if not smv.is_file():
        raise FileNotFoundError("Smokeview file is not ready; wait for FDS to produce the .smv file")
    proc = subprocess.Popen([str(SMOKEVIEW), str(smv)], cwd=out,
                            creationflags=getattr(subprocess, "DETACHED_PROCESS", 0)
                            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
    return {"ok": True, "pid": proc.pid, "message": "Smokeview launched on the AEGIS host desktop"}


def stop(run_id: str) -> dict[str, Any]:
    out = _run_dir(run_id)
    proc = _processes.get(run_id)
    if proc is None or proc.poll() is not None:
        return run_status(run_id)
    # fds_local starts MPI/FDS below cmd.exe; terminate the process tree started for this run.
    subprocess.run(["taskkill.exe", "/PID", str(proc.pid), "/T", "/F"],
                   capture_output=True, text=True, timeout=10, check=False)
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    manifest.update({"state": "stopped", "finished_at": datetime.now(timezone.utc).isoformat(timespec="seconds")})
    _write_manifest(out, manifest)
    return run_status(run_id)


def run_file(run_id: str, name: str) -> Path:
    out = _run_dir(run_id)
    if name not in {p.name for p in out.iterdir() if p.is_file()}:
        raise FileNotFoundError("Unknown run output file")
    p = out / name
    if p.resolve().parent != out.resolve():
        raise FileNotFoundError("Unknown run output file")
    return p


def list_runs() -> list[dict[str, Any]]:
    if not RUNS.exists():
        return []
    result = []
    for p in sorted(RUNS.iterdir(), reverse=True):
        if p.is_dir() and (p / "manifest.json").exists():
            try:
                result.append(run_status(p.name))
            except (OSError, ValueError):
                continue
    return result
