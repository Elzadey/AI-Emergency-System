"""AEGIS Phase 3 (minimal): N people walk out of the real building with JuPedSim.
Every person has an index (A001...), a start room, a planned route (exit / stair + assembly point) and walks ONLY on walkable.json
(no walls).  Upper floors go down the stairs (stair travel time), ground floor people leave through the exits and walk to the assembly point.
Output: Backend/data/building/simulation.json   (played by the Start simulation button)
  python Backend/tools/run_simulation.py --agents 200 --seed 1
"""
import argparse, json, math, random, sys, time
from pathlib import Path
import jupedsim as jps
from shapely.geometry import Polygon, Point

D = Path(__file__).resolve().parents[1] / "data" / "building"
ap = argparse.ArgumentParser()
ap.add_argument("--agents", type=int, default=200); ap.add_argument("--seed", type=int, default=1); ap.add_argument("--max-time", type=float, default=900)
a = ap.parse_args()
rng = random.Random(a.seed)
W = json.loads((D / "walkable.json").read_text(encoding="utf-8"))
DT, REC, STAIR_S_PER_M = 0.05, 0.5, 3.3          # step, record every 0.5 s, 3.3 s per metre of height (~10 s for a 3 m floor)
W_EXIT = {1: 1.0, 2: 1.6}; W_STAIR = {"escape": 1.0, "regular": 1.3}      # emergency rule: escape exits / escape stair first, main entrance second
elev = {f["id"]: f["elevation"] for f in W["floors"]}
mk = lambda ring: Polygon(ring[0], ring[1:])

# ---- one JuPedSim simulation per walkable piece (floor pieces + outdoor pieces)
class Piece:
    def __init__(s, pid, poly, floor):
        s.id, s.poly, s.floor = pid, poly, floor
        s.sim = jps.Simulation(model=jps.CollisionFreeSpeedModel(), geometry=poly, dt=DT)
        s.router = jps.RoutingEngine(poly); s.stages, s.journeys, s.targets = {}, {}, {}
        s.ids = {}                      # jps agent id -> person index
    def target(s, key, zone_poly, label):
        if key not in s.stages:
            s.stages[key] = s.sim.add_exit_stage(zone_poly); s.journeys[key] = s.sim.add_journey(jps.JourneyDescription([s.stages[key]]))
            s.targets[key] = (zone_poly.centroid.x, zone_poly.centroid.y, label)
    def plen(s, p, q):
        try:
            pts = s.router.compute_waypoints(p, q)
        except Exception:
            return 1e9
        return sum(math.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1)) if len(pts) > 1 else math.dist(p, q)
    def route(s, p, q):
        try:
            return [[round(x, 2), round(y, 2)] for x, y in s.router.compute_waypoints(p, q)]
        except Exception:
            return [list(p), list(q)]

pieces, by_comp, out_by_ap = {}, {}, {}
for f in W["floors"]:
    for c in f["components"]:
        if c["exits"] or c["portals"]:
            P = Piece(c["id"], mk(c["polygon"]), f["id"]); pieces[c["id"]] = P; by_comp[c["id"]] = P
            for ex in c["exits"]:
                e = next(x for x in W["exits"] if x["id"] == ex); P.target(("exit", ex), mk(e["zone"]), e["id"])
            for sid in c["portals"]:
                st = next(x for x in W["stairs"] if x["id"] == sid); pr = st["portals"][f["id"]]
                P.target(("stair", sid), Point(pr["center"]).buffer(pr["radius"] * 0.6), sid)
for oc in W["outdoor"]:
    P = Piece(oc["id"], mk(oc["polygon"]), "outdoor"); pieces[oc["id"]] = P
    for apid in oc["assembly"]:
        apt = next(x for x in W["assembly_points"] if x["id"] == apid); P.target(("ap", apid), mk(apt["zone"]), apt["name"]); out_by_ap[apid] = P
comp_of_exit = {ex: c["id"] for f in W["floors"] for c in f["components"] for ex in c["exits"]}
comp_of_portal = {(f["id"], sid): c["id"] for f in W["floors"] for c in f["components"] for sid in c["portals"]}

# ---- people
rooms = [r for r in W["spawn_rooms"] if r["component"] in by_comp]
wts = [r["area_m2"] for r in rooms]
people, taken = [], {}
def inside(rp, rng_):
    mnx, mny, mxx, mxy = rp.bounds
    for _ in range(60):
        p = (rng_.uniform(mnx, mxx), rng_.uniform(mny, mxy))
        if rp.contains(Point(p)):
            return p
polys = {r["room"]: mk(r["polygon"]) for r in rooms}
for i in range(a.agents):
    r = rng.choices(rooms, wts)[0]
    for _ in range(40):
        p = inside(polys[r["room"]], rng)
        if p and all(math.dist(p, q) > 0.55 for q in taken.get(r["component"], [])):
            break
    else:
        continue
    taken.setdefault(r["component"], []).append(p)
    people.append({"id": f"A{len(people)+1:03d}", "n": len(people) + 1, "room": r["room"], "room_name": r["name"], "floor": r["floor"], "start": [round(p[0], 2), round(p[1], 2)],
                   "speed": round(rng.uniform(1.05, 1.45), 2), "comp": r["component"], "path": [], "log": []})
print(f"{len(people)} people placed in {len({p['room'] for p in people})} rooms on {sorted({p['floor'] for p in people})}")

def choose(person, P, pos):
    """cheapest target of this piece: walking length x emergency weight"""
    best = None
    for key, (tx, ty, label) in P.targets.items():
        if key[0] == "exit":
            e = next(x for x in W["exits"] if x["id"] == key[1]); w = W_EXIT[e["priority"]]
        elif key[0] == "stair":
            st = next(x for x in W["stairs"] if x["id"] == key[1]); w = W_STAIR[st["type"]]
            if elev[P.floor] <= min(elev[f] for f in st["floors"]):
                continue           # nothing below this floor on this stair
        else:
            w = 1.0
        c = P.plen(pos, (tx, ty)) * w
        if best is None or c < best[0]:
            best = (c, key, label)
    return best

active = {}     # person n -> state dict
events, now = [], 0.0
def free_pos(P, pos):
    """nearest spot to pos that is walkable and not on top of somebody"""
    others = [ag.position for ag in P.sim.agents()]
    for k in range(80):
        r_ = 0.0 if k == 0 else 0.3 + 0.05 * k
        ang = rng.uniform(0, 6.283); q = (pos[0] + r_ * math.cos(ang), pos[1] + r_ * math.sin(ang))
        if P.poly.buffer(-0.25).contains(Point(q)) and all(math.dist(q, o) > 0.5 for o in others):
            return q
    return None
retry = []      # people waiting (a few steps) for a free spot at an exit / stair landing
def add_to(person, P, pos, t):
    q = free_pos(P, pos)
    if q is None:
        retry.append((person, P, pos)); return
    pos = q
    ch = choose(person, P, pos)
    if ch is None:
        person["log"].append({"t": round(t, 1), "stuck": P.id}); return
    c, key, label = ch
    aid = P.sim.add_agent(jps.CollisionFreeSpeedModelAgentParameters(position=pos, journey_id=P.journeys[key], stage_id=P.stages[key], desired_speed=person["speed"], radius=0.2))
    P.ids[aid] = person["n"]; active[person["n"]] = {"piece": P, "key": key}
    tx, ty, _ = P.targets[key]
    person["log"].append({"t": round(t, 1), "piece": P.id, "target": label, "kind": key[0], "route": P.route(pos, (tx, ty)), "walk_m": round(c, 1)})

for p in people:
    add_to(p, by_comp[p["comp"]], tuple(p["start"]), 0.0)
pending = []    # (arrival_time, person, piece, pos, z0, z1, from_xy)
def rec(t):
    for P in pieces.values():
        z = elev.get(P.floor, 0.0)
        for ag in P.sim.agents():
            n = P.ids.get(ag.id)
            if n: people[n - 1]["path"].append([round(t, 1), round(ag.position[0], 2), round(ag.position[1], 2), round(z, 2)])

rec(0.0); t0 = time.time(); step = 0
while (active or pending or retry) and now < a.max_time:
    for P in pieces.values():
        P.sim.iterate(int(REC / DT))
    now += REC
    # who disappeared this step?
    alive = {P.id: {ag.id for ag in P.sim.agents()} for P in pieces.values()}
    for n, st in list(active.items()):
        P = st["piece"]; aid = next((k for k, v in P.ids.items() if v == n), None)
        if aid in alive[P.id]:
            continue
        del active[n]; person = people[n - 1]; kind, ident = st["key"][0], st["key"][1]
        tx, ty, label = P.targets[st["key"]]; person["path"].append([round(now, 1), round(tx, 2), round(ty, 2), round(elev.get(P.floor, 0.0), 2)])
        if kind == "stair":
            s_ = next(x for x in W["stairs"] if x["id"] == ident); fl = sorted(s_["floors"], key=lambda f: elev[f]); lower = fl[fl.index(P.floor) - 1]
            ptr = s_["portals"][lower]; tc = comp_of_portal[(lower, ident)]; dz = elev[P.floor] - elev[lower]
            ang = rng.uniform(0, 6.28); pos = (ptr["center"][0] + 0.6 * math.cos(ang), ptr["center"][1] + 0.6 * math.sin(ang))
            if not by_comp[tc].poly.contains(Point(pos)): pos = tuple(ptr["center"])
            pending.append((now + dz * STAIR_S_PER_M, person, by_comp[tc], pos, elev[P.floor], elev[lower], (tx, ty), ident, now))
        elif kind == "exit":
            e = next(x for x in W["exits"] if x["id"] == ident); person["exit"] = ident; person["t_exit"] = round(now, 1)
            oc = out_by_ap[e["assembly"]]; add_to(person, oc, tuple(e["outdoor_entry"]), now)
        else:
            person["t_assembly"] = round(now, 1); person["assembly"] = label
    for item in list(retry):
        retry.remove(item); add_to(item[0], item[1], item[2], now)
    for item in list(pending):
        t_arr, person, P, pos, z0, z1, fxy, ident, t_start = item
        if now >= t_arr:
            pending.remove(item)
            # stair travel is drawn as a straight descent between the two portals
            for k in range(1, int((t_arr - t_start) / REC)):
                u = k * REC / (t_arr - t_start); person["path"].append([round(t_start + k * REC, 1), round(fxy[0] + (pos[0] - fxy[0]) * u, 2), round(fxy[1] + (pos[1] - fxy[1]) * u, 2), round(z0 + (z1 - z0) * u, 2)])
            add_to(person, P, pos, now)
    rec(now)
    step += 1
    if step % 60 == 0:
        print(f"  t={now:5.0f}s  walking: {len(active)}  on stairs: {len(pending)}")

done = [p for p in people if "t_assembly" in p]; out = [p for p in people if "t_exit" in p]
res = {"agents": len(people), "out_of_building": len(out), "reached_assembly": len(done), "last_exit_s": max((p['t_exit'] for p in out), default=None), "last_assembly_s": max((p['t_assembly'] for p in done), default=None),
       "still_inside": len(people) - len(out), "by_exit": {}, "by_floor": {}}
for p in out: res["by_exit"][p["exit"]] = res["by_exit"].get(p["exit"], 0) + 1
for p in people: res["by_floor"][p["floor"]] = res["by_floor"].get(p["floor"], 0) + 1
doc = {"version": 1, "seed": a.seed, "dt_record_s": REC, "elevations": elev, "duration_s": now, "result": res, "exits": [{"id": e["id"], "type": e["type"], "priority": e["priority"], "position": e["position"]} for e in W["exits"]],
       "assembly_points": [{"id": x["id"], "name": x["name"], "center": x["center"]} for x in W["assembly_points"]], "stairs": [{"id": s["id"], "type": s["type"], "portals": s["portals"]} for s in W["stairs"]], "people": people}
for p in people: p.pop("comp", None)
(D / "simulation.json").write_text(json.dumps(doc, separators=(",", ":")), encoding="utf-8")
print(f"RESULT {res}\ncompute {time.time()-t0:.0f}s -> simulation.json ({(D/'simulation.json').stat().st_size/1e6:.1f} MB)")
