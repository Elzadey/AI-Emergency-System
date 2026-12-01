from collections import deque
from algorithms.base import Pathfinder


class BFS(Pathfinder):
    name = "BFS"

    def find_path(self, grid, start, goal):
        if start == goal:
            return [start], 0

        queue = deque([start])
        came_from = {}
        visited = {start}
        nodes_explored = 0

        while queue:
            current = queue.popleft()
            nodes_explored += 1

            if current == goal:
                return self._reconstruct(came_from, current), nodes_explored

            for neighbor in grid.neighbors(*current):
                if neighbor not in visited:
                    visited.add(neighbor)
                    came_from[neighbor] = current
                    queue.append(neighbor)

        return [], nodes_explored
