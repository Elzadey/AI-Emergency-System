import json
from environment.cell import CellType
from environment.grid import Grid
from environment.agent import Agent


def load_map(path):
    with open(path) as f:
        data = json.load(f)

    rows = data["grid"]
    height = data.get("height", len(rows))
    width = data.get("width", len(rows[0]))

    cells = [[CellType.from_char(c) for c in row] for row in rows]
    grid = Grid(width, height, cells)

    agents = [Agent(a["id"], a["x"], a["y"]) for a in data.get("agents", [])]
    fire_sources = [(f["x"], f["y"]) for f in data.get("fire_sources", [])]
    exits = [(e["x"], e["y"]) for e in data.get("exits", [])]

    for (fx, fy) in fire_sources:
        grid.set(fx, fy, CellType.FIRE)

    return {
        "name": data.get("name", "unnamed"),
        "grid": grid,
        "agents": agents,
        "fire_sources": fire_sources,
        "exits": exits,
    }
