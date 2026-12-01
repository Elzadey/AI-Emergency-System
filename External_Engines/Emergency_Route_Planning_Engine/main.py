import sys
from environment.map_loader import load_map
from environment.environment import Environment
from algorithms.a_star import AStar
from algorithms.bfs import BFS
from algorithms.dijkstra import Dijkstra
from algorithms.greedy import GreedyBestFirst
from metrics.logger import MetricsLogger
import config


ALGORITHMS = {
    "astar": AStar(),
    "bfs": BFS(),
    "dijkstra": Dijkstra(),
    "greedy": GreedyBestFirst(),
}


def plan_for_agent(algorithm, env, agent, logger):
    path, nodes = algorithm.find_path_to_nearest(env.grid, agent.pos, env.exits)
    agent.assign_path(path)
    logger.record_planning(nodes, len(path))
    return path


def run_simulation(map_path, algo_name="astar"):
    data = load_map(map_path)
    env = Environment(data["grid"], data["agents"], data["fire_sources"],
                      data["exits"], name=data["name"])
    algorithm = ALGORITHMS[algo_name]
    logger = MetricsLogger()
    logger.start_run(algorithm.name, env.name)

    for agent in env.agents:
        plan_for_agent(algorithm, env, agent, logger)

    while not env.all_done() and env.tick < config.MAX_TICKS:
        new_fires = env.update()
        if env.tick % config.MOVE_INTERVAL == 0:
            for agent in env.agents:
                if agent.evacuated or agent.dead:
                    continue
                if agent.path_index + 1 < len(agent.path):
                    nx, ny = agent.path[agent.path_index + 1]
                    if not env.grid.is_walkable(nx, ny):
                        plan_for_agent(algorithm, env, agent, logger)
                        continue
                agent.step_along_path()
        if new_fires:
            for agent in env.agents:
                if agent.evacuated or agent.dead:
                    continue
                remaining = set(agent.path[agent.path_index:])
                if any(cell in remaining for cell in new_fires):
                    plan_for_agent(algorithm, env, agent, logger)

    logger.end_run(env.stats())
    return logger.runs[-1]


if __name__ == "__main__":
    map_file = sys.argv[1] if len(sys.argv) > 1 else "maps/small_office.json"
    algo = sys.argv[2] if len(sys.argv) > 2 else "astar"
    result = run_simulation(map_file, algo)
    print("\n=== Result ===")
    for k, v in result.items():
        if k != "start_time":
            print(f"{k}: {v}")
