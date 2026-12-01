import os
import sys
import glob
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from environment.map_loader import load_map
from environment.environment import Environment
from algorithms.a_star import AStar
from algorithms.bfs import BFS
from algorithms.dijkstra import Dijkstra
from algorithms.greedy import GreedyBestFirst
from algorithms.heuristics import manhattan, euclidean, diagonal
from metrics.logger import MetricsLogger
import config


HEURISTICS = [
    ("Manhattan", manhattan),
    ("Euclidean", euclidean),
    ("Diagonal", diagonal),
]


def build_algorithm_suite():
    suite = []
    for hname, hfunc in HEURISTICS:
        suite.append((f"A* ({hname})", AStar(heuristic=hfunc)))
    suite.append(("BFS", BFS()))
    suite.append(("Dijkstra", Dijkstra()))
    for hname, hfunc in HEURISTICS:
        suite.append((f"Greedy ({hname})", GreedyBestFirst(heuristic=hfunc)))
    return suite


def run_one(map_path, name, algo):
    data = load_map(map_path)
    env = Environment(data["grid"], data["agents"], data["fire_sources"],
                      data["exits"], name=data["name"])
    logger = MetricsLogger()
    logger.start_run(name, env.name)

    for agent in env.agents:
        path, nodes = algo.find_path_to_nearest(env.grid, agent.pos, env.exits)
        agent.assign_path(path)
        logger.record_planning(nodes, len(path))

    while not env.all_done() and env.tick < config.MAX_TICKS:
        new_fires = env.update()
        if env.tick % config.MOVE_INTERVAL == 0:
            for agent in env.agents:
                if agent.evacuated or agent.dead:
                    continue
                if agent.path_index + 1 < len(agent.path):
                    nx, ny = agent.path[agent.path_index + 1]
                    if not env.grid.is_walkable(nx, ny):
                        path, nodes = algo.find_path_to_nearest(
                            env.grid, agent.pos, env.exits)
                        agent.assign_path(path)
                        logger.record_planning(nodes, len(path))
                        continue
                agent.step_along_path()
        if new_fires:
            for agent in env.agents:
                if agent.evacuated or agent.dead:
                    continue
                remaining = set(agent.path[agent.path_index:])
                if any(c in remaining for c in new_fires):
                    path, nodes = algo.find_path_to_nearest(
                        env.grid, agent.pos, env.exits)
                    agent.assign_path(path)
                    logger.record_planning(nodes, len(path))

    logger.end_run(env.stats())
    return logger.runs[-1]


def gather_map_info(map_path):
    data = load_map(map_path)
    env = Environment(data["grid"], data["agents"], data["fire_sources"],
                      data["exits"], name=data["name"])
    return {
        "name": data["name"],
        "size": f"{env.grid.width}x{env.grid.height}",
        "agents": len(data["agents"]),
        "exits": len(data["exits"]),
        "fires": len(data["fire_sources"]),
    }


def format_report(map_results):
    lines = []
    push = lines.append
    bar = "=" * 78
    sub = "-" * 78

    push(bar)
    push("SMART EMERGENCY EVACUATION - ALGORITHM COMPARISON REPORT")
    push(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    push(bar)
    push("")
    push("Algorithms tested:")
    push("  A*           informed search, optimal with admissible heuristic")
    push("  BFS          uninformed, optimal for unit-cost graphs")
    push("  Dijkstra     uninformed, optimal with weighted costs")
    push("  Greedy BFS   informed, NOT optimal - pure heuristic")
    push("")
    push("Heuristics tested (A* and Greedy):")
    push("  Manhattan    |dx| + |dy|        best for 4-connected grids")
    push("  Euclidean    sqrt(dx^2 + dy^2)  best for any-angle movement")
    push("  Diagonal     max(|dx|, |dy|)    best for 8-connected grids")
    push("")
    push("Metrics:")
    push("  Survival     percent of agents that reached an exit alive")
    push("  Nodes        total nodes expanded across all path computations")
    push("  Replans      number of times an agent had to recompute")
    push("  Path Avg     average length of computed paths")
    push("  Runtime      total wall-clock time for the simulation")
    push("")

    for map_path, data in map_results.items():
        info = data["info"]
        runs = data["runs"]
        push(bar)
        push(f"MAP: {info['name']}")
        push(f"  Grid:    {info['size']}")
        push(f"  Agents:  {info['agents']}")
        push(f"  Exits:   {info['exits']}")
        push(f"  Fires:   {info['fires']}")
        push(bar)
        push(f"{'Algorithm':<22}{'Survival':>10}{'Nodes':>10}"
             f"{'Replans':>10}{'Path Avg':>10}{'Runtime':>12}")
        push(sub)
        for r in runs:
            push(
                f"{r['algorithm']:<22}"
                f"{r['survival_rate']*100:>8.0f}% "
                f"{r['total_nodes_explored']:>10}"
                f"{r['total_replans']:>10}"
                f"{r['avg_path_length']:>10.1f}"
                f"{r['duration']*1000:>10.2f}ms"
            )
        push("")
        min_nodes = min(runs, key=lambda r: r['total_nodes_explored'])
        best_surv = max(runs, key=lambda r: r['survival_rate'])
        min_runtime = min(runs, key=lambda r: r['duration'])
        push(f"  Best survival rate:   {best_surv['algorithm']} "
             f"({best_surv['survival_rate']*100:.0f}%)")
        push(f"  Fewest nodes:         {min_nodes['algorithm']} "
             f"({min_nodes['total_nodes_explored']} nodes)")
        push(f"  Fastest runtime:      {min_runtime['algorithm']} "
             f"({min_runtime['duration']*1000:.2f}ms)")
        push("")

    push(bar)
    push("OVERALL TOTALS  (summed across all maps)")
    push(bar)
    algo_totals = {}
    for data in map_results.values():
        for r in data["runs"]:
            a = r["algorithm"]
            if a not in algo_totals:
                algo_totals[a] = {"nodes": 0, "survival": 0,
                                  "runtime": 0, "count": 0}
            algo_totals[a]["nodes"] += r["total_nodes_explored"]
            algo_totals[a]["survival"] += r["survival_rate"]
            algo_totals[a]["runtime"] += r["duration"]
            algo_totals[a]["count"] += 1
    push("")
    push(f"{'Algorithm':<22}{'Avg Survival':>14}{'Total Nodes':>14}"
         f"{'Total Runtime':>16}")
    push(sub)
    for algo, stats in sorted(algo_totals.items(), key=lambda x: x[1]["nodes"]):
        avg_surv = stats["survival"] / stats["count"] * 100
        push(f"{algo:<22}{avg_surv:>12.0f}%  {stats['nodes']:>14}"
             f"{stats['runtime']*1000:>13.2f}ms")
    push("")
    best_overall_nodes = min(algo_totals.items(), key=lambda x: x[1]["nodes"])
    push(f"Most efficient overall: {best_overall_nodes[0]} "
         f"({best_overall_nodes[1]['nodes']} total nodes)")
    push("")
    push("Key takeaways:")
    push("  - A* explores fewer nodes than BFS/Dijkstra thanks to its heuristic.")
    push("  - Manhattan heuristic typically wins on 4-connected grids.")
    push("  - Greedy is fast but can produce longer paths than A*.")
    push("  - BFS and Dijkstra match on unit-cost grids (same expansion order).")
    push("")
    push(bar)

    return "\n".join(lines)


def main():
    map_paths = sorted(glob.glob("maps/*.json"))
    if not map_paths:
        print("No maps found in maps/")
        return

    suite = build_algorithm_suite()
    map_results = {}

    total_runs = len(map_paths) * len(suite)
    current = 0
    for map_path in map_paths:
        info = gather_map_info(map_path)
        print(f"\n=== Map: {info['name']} ===")
        runs = []
        for name, algo in suite:
            current += 1
            print(f"  [{current}/{total_runs}] {name}...", end=" ", flush=True)
            result = run_one(map_path, name, algo)
            runs.append(result)
            print(f"survival {result['survival_rate']*100:.0f}%  "
                  f"nodes {result['total_nodes_explored']}")
        map_results[map_path] = {"info": info, "runs": runs}

    report = format_report(map_results)
    out_path = "benchmark_results.txt"
    with open(out_path, "w") as f:
        f.write(report)
    print(f"\nReport written to {os.path.abspath(out_path)}")


if __name__ == "__main__":
    main()
