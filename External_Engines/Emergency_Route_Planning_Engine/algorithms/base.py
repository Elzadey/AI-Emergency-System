from abc import ABC, abstractmethod


class Pathfinder(ABC):
    name = "base"

    @abstractmethod
    def find_path(self, grid, start, goal):
        """Return (path, nodes_explored). path = list of (x,y), [] if none."""
        pass

    def find_path_to_nearest(self, grid, start, goals):
        best_path = []
        total_nodes = 0
        for goal in goals:
            path, nodes = self.find_path(grid, start, goal)
            total_nodes += nodes
            if path and (not best_path or len(path) < len(best_path)):
                best_path = path
        return best_path, total_nodes

    @staticmethod
    def _reconstruct(came_from, current):
        path = [current]
        while current in came_from:
            current = came_from[current]
            path.append(current)
        return list(reversed(path))
