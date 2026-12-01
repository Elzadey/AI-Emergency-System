import heapq
from algorithms.base import Pathfinder
from algorithms.heuristics import manhattan


class GreedyBestFirst(Pathfinder):
    name = "Greedy"

    def __init__(self, heuristic=manhattan):
        self.heuristic = heuristic

    def find_path(self, grid, start, goal):
        if start == goal:
            return [start], 0

        open_set = [(self.heuristic(start, goal), start)]
        came_from = {}
        visited = {start}
        nodes_explored = 0

        while open_set:
            _, current = heapq.heappop(open_set)
            nodes_explored += 1

            if current == goal:
                return self._reconstruct(came_from, current), nodes_explored

            for neighbor in grid.neighbors(*current):
                if neighbor not in visited:
                    visited.add(neighbor)
                    came_from[neighbor] = current
                    heapq.heappush(open_set, (self.heuristic(neighbor, goal), neighbor))

        return [], nodes_explored
