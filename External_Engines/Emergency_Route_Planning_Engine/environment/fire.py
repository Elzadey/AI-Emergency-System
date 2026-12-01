import random
from environment.cell import CellType


class FireSystem:
    def __init__(self, grid, spread_probability=0.15, spread_interval=8):
        self.grid = grid
        self.spread_probability = spread_probability
        self.spread_interval = spread_interval
        self.tick_count = 0

    def add_fire(self, x, y):
        if self.grid.in_bounds(x, y) and self.grid.get(x, y) != CellType.WALL:
            self.grid.set(x, y, CellType.FIRE)

    def fire_cells(self):
        return self.grid.find_all(CellType.FIRE)

    def update(self):
        self.tick_count += 1
        if self.tick_count % self.spread_interval != 0:
            return []
        new_fires = []
        for (x, y) in self.fire_cells():
            for dx, dy in [(0, -1), (1, 0), (0, 1), (-1, 0)]:
                nx, ny = x + dx, y + dy
                if not self.grid.in_bounds(nx, ny):
                    continue
                cell = self.grid.get(nx, ny)
                if cell in (CellType.FLOOR, CellType.DOOR):
                    if random.random() < self.spread_probability:
                        new_fires.append((nx, ny))
        for (x, y) in new_fires:
            self.grid.set(x, y, CellType.FIRE)
        return new_fires
