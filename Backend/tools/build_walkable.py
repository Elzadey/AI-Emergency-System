"""AEGIS Phase 2.3 — walkable map for the human-simulation engine (JuPedSim).

Built ONLY from files that already exist (nothing is re-extracted from the IFC):
  rooms.json (enclosed voids = the floor area people can stand on) + navigation.json (door positions)
  + building_review.json (YOUR door / stair types) + building_metadata.json (floor elevations).

Output  Backend/data/building/walkable.json      per floor: walkable polygons ("components"), exits, stair portals, spawn rooms, diagnostics
        Backend/data/building/walkable_preview.html   open it in a browser to LOOK at the map (green = has an exit, blue = leads to a stair, red = trapped)

How the map is made
  * every room polygon is floor people can walk on (rooms are already the free space between the walls)
  * every door (IFC doors + doors you added) is a 0.9 m wide passage cut through the wall between the rooms next to it
  * every exit (escape street exit / main entrance) gets a small outdoor apron + an exit zone: an agent that reaches it has left the building
  * every stair that joins floors gets a portal circle on each floor it serves (the engine moves agents between floors there)
  * v2 (auto-repair, because the IFC is missing a lot): every walkable piece that is cut off from an exit / stair gets an ASSUMED link to the nearest one
    (a 0.9 m door if the gap is a wall, a 1.5 m path if it is open ground). Every assumption is listed in walkable.json > auto_links and drawn orange in the preview.
  * Rooms on floor 2/3 that have the exact footprint of a room below, have NO door and no stair are not real floors (roof / void above a room, e.g. the courtyard)
    -> excluded ("phantom_rooms"). To override: Backend/data/building/walkable_overrides.json  {"force_occupied": ["room-2-066", ...]}
  * Assembly points (نقطة تجمع) outside the building: every exit leads along a short outdoor path to the nearest assembly point.
Not modelled yet: the full outdoor site (arcades, street, trees), furniture as obstacles.

Run:  python Backend/tools/build_walkable.py
"""
import json, math, sys
from pathlib import Path

from shapely.geometry import Polygon, Point, LineString, MultiPolygon
import math as _m
from shapely.ops import unary_union, nearest_points
import shapely
from shapely import STRtree

D = Path(__file__).resolve().parents[1] / "data" / "building"
DOOR_W, INTO_ROOM, APRON, AGENT_R, PORTAL_R = 0.9, 0.18, 2.4, 0.2, 1.4
PATH_W, AUTO_DOOR_MAX, AUTO_PATH_MAX, AP_R, SQUARE_IOU = 1.5, 1.2, 90.0, 4.0, 0.85
EXIT_PRIORITY = {"escape_exit": 1, "main_entrance": 2}


def load(n, req=True):
    p = D / n
    if not p.exists():
        if req:
            sys.exit(f"missing {p}")
        return None
    return json.loads(p.read_text(encoding="utf-8"))


def rings(g):
    """shapely Polygon -> [[exterior], [hole], ...] rounded"""
    r = lambda c: [[round(x, 3), round(y, 3)] for x, y in c]
    return [r(g.exterior.coords)] + [r(h.coords) for h in g.interiors]


def parts(g):
    if g.is_empty:
        return []
    return [g] if g.geom_type == "Polygon" else [p for p in g.geoms if p.geom_type == "Polygon"]


def bridge(P, room_polys):
    """0.9 m wide strip from the door centre into every room next to it (overlaps the rooms by INTO_ROOM so they fuse)"""
    out = []
    for rp in room_polys:
        q = nearest_points(rp, P)[0]
        v = (q.x - P.x, q.y - P.y)
        L = math.hypot(*v)
        if L < 1e-6:
            out.append(P.buffer(DOOR_W / 2)); continue
        u = (v[0] / L, v[1] / L)
        end = (q.x + u[0] * INTO_ROOM, q.y + u[1] * INTO_ROOM)
        out.append(LineString([(P.x, P.y), end]).buffer(DOOR_W / 2, cap_style=2))
        out.append(P.buffer(DOOR_W / 2 * 0.9))
    return unary_union(out)


def strip(p, q, w, ext=0.2):
    dx, dy = q.x - p.x, q.y - p.y
    L = math.hypot(dx, dy) or 1e-6
    u = (dx / L, dy / L)
    return LineString([(p.x - u[0] * ext, p.y - u[1] * ext), (q.x + u[0] * ext, q.y + u[1] * ext)]).buffer(w / 2, cap_style=2)


def iou(a, b):
    u = a.union(b).area
    return a.intersection(b).area / u if u else 0


def main():
    rooms, nav, rev, meta = load("rooms.json"), load("navigation.json"), load("building_review.json"), load("building_metadata.json")
    ov = load("walkable_overrides.json", req=False) or {}
    force_occ = set(ov.get("force_occupied", []))
    floors = [f for f in meta["floors"] if any(r["floor"] == f["id"] for r in rooms)]
    floors.sort(key=lambda f: f["elevation"])
    manual = {m["id"]: m for m in rev.get("manual", [])}
    all_poly = {r["id"]: Polygon(r["polygon"]).buffer(0) for r in rooms}
    R = {r["id"]: r for r in rooms}
    out_floors, exits, stairs_out, spawn, doors_out, links, phantoms = [], [], [], [], [], [], []
    diag = {"floors": {}, "warnings": []}
    # stair centres (only stairs that join floors)
    stair_pts = {}
    for sid, s in rev["stairs"].items():
        if s["type"] != "ignore" and len(s.get("connects_floors", [])) >= 2:
            ns = next((x for x in nav["stairs"] if x["id"] == sid), None)
            stair_pts[sid] = (ns["center"][:2] if ns else manual[sid]["position"], s)

    for fi, fl in enumerate(floors):
        fid = fl["id"]
        fr = [r for r in rooms if r["floor"] == fid]
        dl = [{"id": d["id"], "pos": d["position"][:2]} for d in nav["doors"] if d["floor"] == fid]
        dl += [{"id": m["id"], "pos": m["position"]} for m in manual.values() if m["kind"] == "door" and m["floor"] == fid]
        dl = [d for d in dl if rev["doors"].get(d["id"], {}).get("type", "normal") != "ignore"]
        dpts = [Point(d["pos"]) for d in dl]
        ndoors = {r["id"]: len(r["doors"]) + sum(1 for P in dpts if all_poly[r["id"]].distance(P) <= 0.8 and r["doors"] == []) for r in fr}

        # ---- phantom rooms (no door, same footprint as a room below, no stair) = roof / void above, not a real floor
        lower = [r for r in rooms if next(f for f in floors if f["id"] == r["floor"])["elevation"] < fl["elevation"]]
        ph = set()
        for r in fr:
            if fi == 0 or ndoors[r["id"]] > 0 or r["id"] in force_occ:
                continue
            if any(all_poly[r["id"]].buffer(0.5).contains(Point(c)) for c, _ in stair_pts.values()):
                continue
            for q in lower:
                if iou(all_poly[r["id"]], all_poly[q["id"]]) >= SQUARE_IOU and (len(q["doors"]) > 0 or q["kind"] == "open_space"):
                    ph.add(r["id"]); phantoms.append({"id": r["id"], "floor": fid, "area_m2": r["area_m2"], "same_footprint_as": q["id"], "polygon": rings(all_poly[r["id"]]),
                                                       "reason": "no door, no stair, same footprint as " + q["id"] + (" (open courtyard)" if q["kind"] == "open_space" else " which has doors") + " -> roof / void above, not a floor"}); break
        fr_ok = [r for r in fr if r["id"] not in ph]
        rp = {r["id"]: all_poly[r["id"]] for r in fr_ok}
        ids = list(rp)
        tree = STRtree([rp[i] for i in ids])
        near = lambda P, tol=0.8: [ids[i] for i in tree.query(P.buffer(tol)) if rp[ids[i]].distance(P) <= tol]

        # ---- doors
        pieces, n_door, n_exit = [], 0, 0
        for d in dl:
            t = rev["doors"].get(d["id"], {}).get("type", "normal")
            P = Point(d["pos"]); nb = near(P)
            if not nb:
                continue
            doors_out.append({"id": d["id"], "floor": fid, "type": t, "position": [round(d["pos"][0], 3), round(d["pos"][1], 3)], "rooms": nb})
            if t in EXIT_PRIORITY:
                rpoly = rp[min(nb, key=lambda i: rp[i].distance(P))]
                q = nearest_points(rpoly.boundary, P)[0]
                v = (P.x - q.x, P.y - q.y); L = math.hypot(*v)
                if L < 1e-3:
                    c = rpoly.centroid; v = (P.x - c.x, P.y - c.y); L = math.hypot(*v) or 1
                n = (v[0] / L, v[1] / L)
                if any(rp[i].contains(Point(P.x + n[0] * 1.2, P.y + n[1] * 1.2)) for i in ids):
                    n = (-n[0], -n[1]); diag["warnings"].append(f"exit {d['id']}: apron direction flipped (door between two rooms?)")
                apron = LineString([(P.x - n[0] * 0.3, P.y - n[1] * 0.3), (P.x + n[0] * APRON, P.y + n[1] * APRON)]).buffer(0.8, cap_style=2)
                zone = LineString([(P.x + n[0] * (APRON - 0.8), P.y + n[1] * (APRON - 0.8)), (P.x + n[0] * APRON, P.y + n[1] * APRON)]).buffer(0.8, cap_style=2)
                pieces += [apron, bridge(P, [rpoly])]
                exits.append({"id": f"EXIT-{len(exits)+1:02d}", "door": d["id"], "floor": fid, "type": t, "priority": EXIT_PRIORITY[t],
                              "position": [round(P.x, 3), round(P.y, 3)], "outward": [round(n[0], 3), round(n[1], 3)], "zone": rings(zone),
                              "outdoor_entry": [round(P.x + n[0] * (APRON - 0.4), 3), round(P.y + n[1] * (APRON - 0.4), 3)], "rooms": nb})
                n_exit += 1
            elif len(nb) >= 2:
                pieces.append(bridge(P, [rp[i] for i in nb])); n_door += 1
        walk = unary_union(list(rp.values()) + pieces).buffer(0.03).buffer(-0.03).buffer(0)

        # ---- anchors = exits and stairs of this floor; every cut-off piece that has real doors gets an assumed link
        anchors = [Point(e["position"]) for e in exits if e["floor"] == fid] + [Point(c) for c, s in stair_pts.values() if fid in s["connects_floors"]]
        def has_door_rooms(poly):
            bp = poly.buffer(0.05); shapely.prepare(bp)
            return any(ndoors[i] > 0 and bp.contains(rp[i].representative_point()) for i in ids)
        maxgap = AUTO_PATH_MAX if fi == 0 else AUTO_DOOR_MAX
        _parts = parts(walk); _anch = set()
        for a in anchors:                      # an exit / stair belongs to the ONE piece nearest to it
            dd = [(c.distance(a), k) for k, c in enumerate(_parts)]
            if dd and min(dd)[0] <= 3.0:
                _anch.add(min(dd)[1])
        cs = [[c, k in _anch, c.simplify(0.15)] for k, c in enumerate(_parts)]   # [polygon, has exit/stair?, light copy for distances]
        dcache = {}
        def dist(l, a):
            k = (id(l), id(a))
            if k not in dcache:
                dcache[k] = l[2].distance(a[2])
            return dcache[k]
        for _ in range(120):
            anch = [c for c in cs if c[1]]
            loose = [c for c in cs if not c[1] and (fi == 0 or has_door_rooms(c[0]))]
            if not loose or not anch:
                break
            d, cl, ca = min(((dist(l, a_), l, a_) for l in loose for a_ in anch), key=lambda t: t[0])
            if d > maxgap:
                break
            p, q = nearest_points(cl[0], ca[0]); d = p.distance(q)
            kind = "auto_door" if d <= AUTO_DOOR_MAX else "auto_path"
            merged = unary_union([cl[0], ca[0], strip(p, q, DOOR_W if kind == "auto_door" else PATH_W, 0.25 if kind == "auto_door" else 0.4)]).buffer(0.03).buffer(-0.03).buffer(0)
            links.append({"floor": fid, "kind": kind, "gap_m": round(d, 2), "from": [round(p.x, 2), round(p.y, 2)], "to": [round(q.x, 2), round(q.y, 2)],
                          "rooms_joined": [i for i in ids if cl[0].buffer(0.05).contains(rp[i].representative_point())][:6]})
            cs = [c for c in cs if c is not cl and c is not ca] + [[merged, True, merged.simplify(0.15)]]
        walk = unary_union([c[0] for c in cs])
        comps = [{"id": f"{fid}-c{i+1:02d}", "poly": p} for i, p in enumerate(sorted(parts(walk), key=lambda p: -p.area))]

        # ---- stair portals
        for sid, (c, s) in stair_pts.items():
            if fid not in s["connects_floors"]:
                continue
            P = Point(c); snapped = False
            if not walk.contains(P):
                q = nearest_points(walk, P)[0]
                if q.distance(P) <= 3.0:
                    P, snapped = q, True
                else:
                    diag["warnings"].append(f"{sid} on {fid}: centre is {q.distance(P):.1f} m from walkable area -> no portal"); continue
            ent = next((x for x in stairs_out if x["id"] == sid), None)
            if not ent:
                ent = {"id": sid, "type": s["type"], "priority": 1 if s["type"] == "escape" else 2, "floors": s["connects_floors"], "portals": {}}
                stairs_out.append(ent)
            ent["portals"][fid] = {"center": [round(P.x, 3), round(P.y, 3)], "radius": PORTAL_R, "snapped": snapped}
        for cpt in comps:
            bp = cpt["poly"].buffer(0.05); shapely.prepare(bp)
            cpt["exits"] = [e["id"] for e in exits if e["floor"] == fid and bp.contains(Point(e["position"]))]
            cpt["portals"] = [s["id"] for s in stairs_out if fid in s["portals"] and bp.contains(Point(s["portals"][fid]["center"]))]
            cpt["rooms"] = [i for i in ids if bp.contains(rp[i].representative_point())]

        # ---- spawn rooms: real rooms with at least one door, inside a component that has an exit or a stair
        verdict = {"exit": 0, "stair": 0, "trapped": []}
        for r in fr_ok:
            cpt = next((c for c in comps if r["id"] in c["rooms"]), None)
            ok = bool(cpt and (cpt["exits"] or cpt["portals"]))
            inner = rp[r["id"]].buffer(-0.3)
            if r["kind"] == "room" and r["area_m2"] >= 3 and not inner.is_empty and ndoors[r["id"]] > 0 and ok:
                spawn.append({"room": r["id"], "name": r["name"], "floor": fid, "area_m2": r["area_m2"], "component": cpt["id"],
                              "polygon": rings(max(parts(inner), key=lambda p: p.area))})
            if ok and cpt["exits"]:
                verdict["exit"] += 1
            elif ok:
                verdict["stair"] += 1
            elif r["area_m2"] >= 3 and r["kind"] == "room" and ndoors[r["id"]] > 0:
                verdict["trapped"].append(r["id"])
        diag["floors"][fid] = {"rooms": len(fr), "phantom_rooms": len(ph), "doors_bridged": n_door, "exits": n_exit, "components": len(comps), "walkable_m2": round(walk.area),
                               "rooms_with_exit_here": verdict["exit"], "rooms_reaching_a_stair": verdict["stair"], "trapped_rooms_with_doors": verdict["trapped"],
                               "auto_links": sum(1 for l in links if l["floor"] == fid)}
        out_floors.append({"id": fid, "name": fl["name"], "elevation": fl["elevation"], "components": [
            {"id": c["id"], "area_m2": round(c["poly"].area, 1), "polygon": rings(c["poly"].simplify(0.01)), "rooms": c["rooms"], "exits": c["exits"], "portals": c["portals"],
             "role": "exit" if c["exits"] else "stair" if c["portals"] else "isolated"} for c in comps]})

    el = {f["id"]: f["elevation"] for f in meta["floors"]}
    for s in stairs_out:
        fs = sorted(s["floors"], key=lambda f: el[f]); s["floors"] = [f for f in fs if f in s["portals"]]
        s["height_m"] = round(el[fs[-1]] - el[fs[0]], 2)

    # ---- assembly points (outside, one per wing) + the outdoor paths that lead to them
    building = unary_union([all_poly[r["id"]] for r in rooms if r["floor"] == floors[0]["id"] and r["kind"] == "room"])
    anyroom = unary_union([all_poly[r["id"]] for r in rooms if r["floor"] == floors[0]["id"]])
    site_c = building.centroid
    aps, outdoor_parts = [], []
    building_b = building.buffer(0.2); shapely.prepare(building_b); shapely.prepare(building); shapely.prepare(anyroom)
    def clear(E, C):
        return not building_b.intersects(LineString([E, C]).buffer(0.8))
    for e in sorted(exits, key=lambda e: e["priority"]):
        E = Point(e["outdoor_entry"]); n = e["outward"]; chosen = None
        for ap_ in aps:
            if E.distance(Point(ap_["center"])) <= 24 and clear(E, Point(ap_["center"])):
                chosen = ap_; break
        if not chosen:
            best = None
            for ang in (0, 20, -20, 40, -40, 60, -60, 80, -80):
                ca, sa = math.cos(math.radians(ang)), math.sin(math.radians(ang))
                u = (n[0] * ca - n[1] * sa, n[0] * sa + n[1] * ca)
                for dist in (14, 12, 10, 8, 6):
                    C = Point(E.x + u[0] * dist, E.y + u[1] * dist)
                    if not anyroom.contains(C) and clear(E, C) and not building.intersects(C.buffer(AP_R)):
                        sc = (abs(ang), -dist)
                        if best is None or sc < best[0]:
                            best = (sc, C)
                        break
            C = best[1] if best else Point(E.x + n[0] * 3.0, E.y + n[1] * 3.0)
            ang = math.degrees(math.atan2(C.y - site_c.y, C.x - site_c.x)) % 360
            name = ["East", "North-East", "North", "North-West", "West", "South-West", "South", "South-East"][int(((ang + 22.5) % 360) // 45)]
            chosen = {"id": f"AP-{len(aps)+1}", "name": f"Assembly point {len(aps)+1} ({name})", "center": [round(C.x, 3), round(C.y, 3)], "radius": AP_R,
                      "zone": rings(C.buffer(2.5)), "exits": [], "clear_path": best is not None}
            if best is None:
                diag["warnings"].append(f"{e['id']}: no clear outdoor path to an assembly point, using a spot right outside the door")
            aps.append(chosen)
        chosen["exits"].append(e["id"]); e["assembly"] = chosen["id"]
        outdoor_parts += [strip(E, Point(chosen["center"]), 1.6, 0.0), E.buffer(0.9), Point(chosen["center"]).buffer(AP_R)]
    out_union = unary_union(outdoor_parts).buffer(0.02).buffer(-0.02).buffer(0) if outdoor_parts else Polygon()
    outdoor = []
    for i, p in enumerate(sorted(parts(out_union), key=lambda p: -p.area)):
        outdoor.append({"id": f"out-c{i+1:02d}", "area_m2": round(p.area, 1), "polygon": rings(p.simplify(0.01)),
                        "assembly": [a["id"] for a in aps if p.buffer(0.05).contains(Point(a["center"]))],
                        "exits": [e["id"] for e in exits if p.buffer(0.1).contains(Point(e["outdoor_entry"]))]})

    doc = {"version": 2, "units": "m", "agent_radius_m": AGENT_R, "policy": rev.get("policy"), "floors": out_floors, "exits": exits, "stairs": stairs_out,
           "assembly_points": aps, "outdoor": outdoor, "spawn_rooms": spawn, "doors": doors_out, "auto_links": links, "phantom_rooms": phantoms, "diagnostics": diag}
    (D / "walkable.json").write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    preview(doc)
    print(f"walkable.json written: {len(spawn)} spawn rooms, {len(exits)} exits, {len(aps)} assembly points, {len(stairs_out)} stairs, {len(links)} assumed links, {len(phantoms)} phantom rooms")
    for fid, d in diag["floors"].items():
        print(f"  {fid}: walkable {d['walkable_m2']} m2 | comps {d['components']} | rooms: exit {d['rooms_with_exit_here']} / via stair {d['rooms_reaching_a_stair']} / trapped {len(d['trapped_rooms_with_doors'])} | phantom {d['phantom_rooms']} | auto links {d['auto_links']}")
    for w_ in diag["warnings"]:
        print("  WARNING", w_)


def preview(doc):
    col = {"exit": "#bfe8c8", "stair": "#bcd7f5", "isolated": "#f4b9b3"}
    svgs = []
    for f in doc["floors"]:
        allp = [p for c in f["components"] for r in c["polygon"][:1] for p in r]
        xs, ys = [p[0] for p in allp], [p[1] for p in allp]
        x0, x1, y0, y1 = min(xs) - 5, max(xs) + 5, min(ys) - 5, max(ys) + 5
        body = []
        for c in f["components"]:
            d = " ".join("M" + " L".join(f"{x},{-y}" for x, y in r) + "Z" for r in c["polygon"])
            body.append(f'<path d="{d}" fill="{col[c["role"]]}" fill-rule="evenodd" stroke="#33415c" stroke-width="0.12"><title>{c["id"]} · {c["area_m2"]} m² · {c["role"]}</title></path>')
        for e in doc["exits"]:
            if e["floor"] == f["id"]:
                body.append(f'<path d="{" ".join("M"+" L".join(f"{x},{-y}" for x,y in r)+"Z" for r in e["zone"])}" fill="{"#8e1b14" if e["priority"]==1 else "#1d6fd8"}" opacity=".85"><title>{e["id"]} {e["type"]} priority {e["priority"]}</title></path>')
        for s in doc["stairs"]:
            if f["id"] in s["portals"]:
                p = s["portals"][f["id"]]; body.append(f'<circle cx="{p["center"][0]}" cy="{-p["center"][1]}" r="{p["radius"]}" fill="#f0c24b" stroke="#000" stroke-width="0.15"><title>{s["id"]} {s["type"]}</title></circle><text x="{p["center"][0]+1.6}" y="{-p["center"][1]}" font-size="2.4" fill="#222">{s["id"]}</text>')
        svgs.append(f'<h2>{f["name"]} <small>({f["id"]}, +{f["elevation"]} m)</small></h2><svg viewBox="{x0} {-y1} {x1-x0} {y1-y0}" style="width:100%;max-height:80vh;background:#fff;border:1px solid #ccc">{"".join(body)}</svg>')
    leg = '<p><b>Legend:</b> <span style="background:#bfe8c8">green = leads to an exit</span> · <span style="background:#bcd7f5">blue = leads to a stair</span> · <span style="background:#f4b9b3">red = isolated (nobody can leave from here)</span> · dark red = escape exit · blue block = main entrance · yellow = stair portal</p>'
    (D / "walkable_preview.html").write_text(f'<!doctype html><meta charset="utf-8"><title>AEGIS walkable map</title><body style="font-family:system-ui;margin:20px">{leg}{"".join(svgs)}</body>', encoding="utf-8")


if __name__ == "__main__":
    main()
