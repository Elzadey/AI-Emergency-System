"""AEGIS Phase 2.3 smoke test: put people in ONE walkable component of the real building and let JuPedSim evacuate them.
Proves that walkable.json + the engine work together (it is NOT the final simulation).
  python Backend/tools/smoke_jupedsim.py                       # floor-1, biggest component that has exits, 150 people
  python Backend/tools/smoke_jupedsim.py --floor floor-1 --component floor-1-c05 --agents 300 --record out.sqlite
"""
import argparse, json, math, random, sys, time
from pathlib import Path
import jupedsim as jps
from shapely.geometry import Polygon, Point

D = Path(__file__).resolve().parents[1] / "data" / "building"
ap = argparse.ArgumentParser()
ap.add_argument("--floor", default="floor-1"); ap.add_argument("--component", default=None); ap.add_argument("--agents", type=int, default=150)
ap.add_argument("--seed", type=int, default=1); ap.add_argument("--max-time", type=float, default=400); ap.add_argument("--record", default=None)
a = ap.parse_args()

w = json.loads((D / "walkable.json").read_text(encoding="utf-8"))
fl = next(f for f in w["floors"] if f["id"] == a.floor)
comps = [c for c in fl["components"] if c["exits"]]
if not comps:
    sys.exit(f"{a.floor} has no component with an exit (upper floors leave through stair portals, not exits)")
comp = next((c for c in comps if c["id"] == a.component), None) if a.component else max(comps, key=lambda c: c["area_m2"])
if comp is None:
    sys.exit(f"component {a.component} not found / has no exit. Options: {[c['id'] for c in comps]}")
poly = Polygon(comp["polygon"][0], comp["polygon"][1:])
exits = [e for e in w["exits"] if e["id"] in comp["exits"]]
print(f"{comp['id']}: {comp['area_m2']} m2, {len(comp['rooms'])} rooms, exits: " + ", ".join(f"{e['id']}(P{e['priority']})" for e in exits))

sim = jps.Simulation(model=jps.CollisionFreeSpeedModel(), geometry=poly, dt=0.05,
                     trajectory_writer=jps.SqliteTrajectoryWriter(output_file=Path(a.record)) if a.record else None)
stage, journey = {}, {}
for e in exits:
    stage[e["id"]] = sim.add_exit_stage(Polygon(e["zone"][0]))
    journey[e["id"]] = sim.add_journey(jps.JourneyDescription([stage[e["id"]]]))
router = jps.RoutingEngine(poly)
def plen(p, q):
    pts = router.compute_waypoints(p, q); return sum(math.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1)) if len(pts) > 1 else math.dist(p, q)

# people: random positions inside the spawn rooms of this component
rng = random.Random(a.seed)
rooms = [s for s in w["spawn_rooms"] if s["component"] == comp["id"]]
weights = [s["area_m2"] for s in rooms]
chosen, used = {}, 0
t0 = time.time()
for _ in range(a.agents):
    s = rng.choices(rooms, weights)[0]; rp = Polygon(s["polygon"][0], s["polygon"][1:]); mnx, mny, mxx, mxy = rp.bounds
    for _ in range(50):
        p = (rng.uniform(mnx, mxx), rng.uniform(mny, mxy))
        if rp.contains(Point(p)) and all(math.dist(p, q) > 0.5 for q, _ in chosen.values()):
            break
    else:
        continue
    # emergency rule: escape exits first (priority 1), main entrance second -> main entrance counts 1.6x longer
    best = min(exits, key=lambda e: plen(p, tuple(e["position"])) * (1.0 if e["priority"] == 1 else 1.6))
    aid = sim.add_agent(jps.CollisionFreeSpeedModelAgentParameters(position=p, journey_id=journey[best["id"]], stage_id=stage[best["id"]],
                                                                  desired_speed=rng.uniform(1.0, 1.4), radius=0.2))
    chosen[aid] = (p, best["id"]); used += 1
print(f"placed {used} agents ({time.time()-t0:.1f}s)")
start = sim.agent_count()
t0 = time.time(); last = start; per = {}; alive = set(chosen)
while sim.agent_count() > 0 and sim.elapsed_time() < a.max_time:
    sim.iterate(20)
    now = {ag.id for ag in sim.agents()}
    for aid in alive - now: per[chosen[aid][1]] = per.get(chosen[aid][1], 0) + 1
    alive = now
    if int(sim.elapsed_time()) % 30 == 0 and sim.agent_count() != last:
        last = sim.agent_count(); print(f"  t={sim.elapsed_time():5.0f}s  still inside: {last}")
done = start - sim.agent_count()
print(f"RESULT: {done}/{start} left the building, evacuation time {sim.elapsed_time():.0f} s  (compute {time.time()-t0:.0f} s)")
print("exits used:", per)
if sim.agent_count():
    print("still inside:", sim.agent_count(), "-> blocked or too slow (increase --max-time)")
