from environment.fire import FireSystem
from environment.cell import CellType
import config


class Environment:
    def __init__(self, grid, agents, fire_sources, exits, name="unnamed"):
        self.name = name
        self.grid = grid
        self.agents = agents
        self.exits = exits
        self.fire = FireSystem(
            grid,
            spread_probability=config.FIRE_SPREAD_PROBABILITY,
            spread_interval=config.FIRE_SPREAD_INTERVAL,
        )
        self.tick = 0

    def update(self):
        new_fires = self.fire.update()
        for agent in self.agents:
            if agent.evacuated or agent.dead:
                continue
            if self.grid.get(agent.x, agent.y) == CellType.FIRE:
                agent.dead = True
                continue
            if (agent.x, agent.y) in self.exits:
                agent.evacuated = True
        self.tick += 1
        return new_fires

    def all_done(self):
        return all(a.evacuated or a.dead for a in self.agents)

    def stats(self):
        evacuated = sum(1 for a in self.agents if a.evacuated)
        dead = sum(1 for a in self.agents if a.dead)
        total = len(self.agents)
        return {
            "evacuated": evacuated,
            "dead": dead,
            "total": total,
            "survival_rate": evacuated / total if total else 0,
        }
