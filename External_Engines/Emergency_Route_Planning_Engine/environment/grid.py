from environment.cell import CellType, is_walkable


class Grid:
    def __init__(self, width, height, cells):
        self.width = width
        self.height = height
        self.cells = cells

    def in_bounds(self, x, y):
        return 0 <= x < self.width and 0 <= y < self.height

    def is_walkable(self, x, y):
        return self.in_bounds(x, y) and is_walkable(self.cells[y][x])

    def get(self, x, y):
        if self.in_bounds(x, y):
            return self.cells[y][x]
        return CellType.WALL

    def set(self, x, y, cell_type):
        if self.in_bounds(x, y):
            self.cells[y][x] = cell_type

    def neighbors(self, x, y):
        for dx, dy in [(0, -1), (1, 0), (0, 1), (-1, 0)]:
            nx, ny = x + dx, y + dy
            if self.is_walkable(nx, ny):
                yield (nx, ny)

    def find_all(self, cell_type):
        return [(x, y) for y in range(self.height)
                for x in range(self.width)
                if self.cells[y][x] == cell_type]
