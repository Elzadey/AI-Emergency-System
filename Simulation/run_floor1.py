"""AEGIS - floor-1 evacuation smoke test on the real building (JuPedSim 2.0.0).

Each detached wing is one independent simulation. Priority-1 exits (escape_exit)
win over main_entrance, following building_review.json.

    python run_floor1.py                  # 30 agents per wing
    python run_floor1.py --agents 80 --wing W03
"""
import argparse
import csv
import json
import pathlib
import traceback

import jupedsim as jps

HERE = pathlib.Path(__file__).parent
MAX_SECONDS = 600.0


def run(wing, n_agents, out_dir):
    builder = jps.GeometryBuilder()
    region = builder.add_region(
        boundary=wing["boundary"], holes=wing["holes"], height=0.0, name=wing["id"]
    )
    sim = jps.Simulation(
        model=jps.CollisionFreeSpeedModel(),
        geometry=builder.build(),
        trajectory_writer=jps.Hdf5TrajectoryWriter(
            output_file=out_dir / f"floor1_{wing['id']}.h5"
        ),
    )
    best = min(wing["exits"], key=lambda e: e["priority"])
    exit_ = sim.add_target(jps.Exit([(best["polygon"], region)]))
    route = sim.add_route([jps.FixedTransition(jps.AGENT_LOCATION, exit_)])

    added = rejected = 0
    for x, y in wing["spawn_points"]:
        if added == n_agents:
            break
        try:
            sim.add_agent(
                region.at(x, y),
                route=route,
                state=jps.CollisionFreeSpeedModelState(radius=0.2),
            )
            added += 1
        except Exception as error:  # report it, keep going
            rejected += 1
            if rejected == 1:
                print(f"  {wing['id']} first rejected agent at {(x, y)}: {error}")

    with sim:
        while sim.agent_count() > 0 and sim.elapsed_time() < MAX_SECONDS:
            sim.iterate()
        left = sim.agent_count()
        seconds = sim.elapsed_time()
    return {
        "wing": wing["id"],
        "exit_type": best["type"],
        "exit_door": best["door"],
        "agents": added,
        "rejected": rejected,
        "not_evacuated": left,
        "time_s": round(seconds, 1),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--agents", type=int, default=30, help="agents per wing")
    parser.add_argument("--wing", help="run a single wing, e.g. W03")
    args = parser.parse_args()

    data = json.loads((HERE / "floor1_geometry.json").read_text())
    out_dir = HERE / "results"
    out_dir.mkdir(exist_ok=True)
    rows = []
    for wing in data["wings"]:
        if args.wing and wing["id"] != args.wing:
            continue
        try:
            row = run(wing, args.agents, out_dir)
            rows.append(row)
            print(row)
        except Exception:
            print(f"{wing['id']} FAILED:")
            traceback.print_exc()
    if rows:
        with open(out_dir / "summary.csv", "w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=rows[0].keys())
            writer.writeheader()
            writer.writerows(rows)


if __name__ == "__main__":
    main()
