import json, random, pathlib
import matplotlib.pyplot as plt
from shapely.geometry import Point, box
from shapely.ops import unary_union
import jupedsim as jps

N_AGENTS = 80          # عدد الاشخاص
FLOOR = 0              # الدور (0 = الارضي)
FIRE = []              # مناطق الحريق، مثال: [(40, 16, 52, 20)]  (x0,y0,x1,y1)
random.seed(1)

# ---------- 1) بناء المساحة اللي الناس تمشي فيها ----------
fl = json.load(open("hospital2_geometry.json"))["floors"][FLOOR]
parts  = [box(*c) for c in fl["corridors"]]
parts += [box(*r["rect"]) for r in fl["rooms"]]
exits  = fl["exits"]
parts += [box(*e["rect"]) for e in exits]
walkable = unary_union(parts)
walkable = walkable.difference(unary_union([box(*w) for w in fl["walls"]]))
walkable = walkable.difference(unary_union([box(*o).buffer(0.05) for o in fl["obstacles"]]))
if FIRE:
    walkable = walkable.difference(unary_union([box(*f) for f in FIRE]))
if walkable.geom_type == "MultiPolygon":
    walkable = max(walkable.geoms, key=lambda g: g.area)
print("walkable area (m2):", round(walkable.area, 1))

# ---------- 2) توزيع الناس ----------
rooms = [r for r in fl["rooms"] if r["type"] != "stair"]
safe = walkable.buffer(-0.35)
positions = []
tries = 0
while len(positions) < N_AGENTS and tries < 50000:
    tries += 1
    r = random.choice(rooms)
    x0, y0, x1, y1 = r["rect"]
    p = (random.uniform(x0 + .5, x1 - .5), random.uniform(y0 + .5, y1 - .5))
    if not safe.contains(Point(p)): continue
    if any((p[0]-q[0])**2 + (p[1]-q[1])**2 < 0.6**2 for q in positions): continue
    positions.append(p)
print("agents placed:", len(positions))

# ---------- 3) المحاكاة ----------
sim = jps.Simulation(
    model=jps.CollisionFreeSpeedModel(),
    geometry=walkable,
    trajectory_writer=jps.SqliteTrajectoryWriter(output_file=pathlib.Path("evacuation_floor0.sqlite")),
)
usable = [e for e in exits if walkable.buffer(0.01).contains(box(*e["rect"]).centroid)]
stage_ids, journey_ids = [], []
for e in usable:
    s = sim.add_exit_stage(list(box(*e["rect"]).exterior.coords)[:-1])
    j = sim.add_journey(jps.JourneyDescription([s]))
    stage_ids.append(s); journey_ids.append(j)

centers = [box(*e["rect"]).centroid for e in usable]
for p in positions:
    i = min(range(len(centers)), key=lambda k: Point(p).distance(centers[k]))
    sim.add_agent(jps.CollisionFreeSpeedModelAgentParameters(
        position=p, journey_id=journey_ids[i], stage_id=stage_ids[i],
        desired_speed=random.uniform(1.0, 1.4), radius=0.2))

while sim.agent_count() > 0 and sim.iteration_count() < 100000:
    sim.iterate()
print(f"Evacuation time: {sim.elapsed_time():.1f} seconds")
print("agents left:", sim.agent_count())

# ---------- 4) رسم ----------
fig, ax = plt.subplots(figsize=(8, 9))
xs, ys = walkable.exterior.xy
ax.fill(xs, ys, color="#e8f0f8"); ax.plot(xs, ys, "k", lw=1)
for h in walkable.interiors:
    hx, hy = h.xy; ax.fill(hx, hy, color="gray")
ax.scatter(*zip(*positions), s=10, c="red")
for c in centers: ax.scatter(c.x, c.y, c="green", marker="s", s=50)
for f in FIRE: ax.add_patch(plt.Rectangle(f[:2], f[2]-f[0], f[3]-f[1], color="orange", alpha=.7))
ax.set_aspect("equal"); ax.set_title(f"Floor {FLOOR}: {len(positions)} agents")
plt.savefig("floor0_setup.png", dpi=120); plt.show()
