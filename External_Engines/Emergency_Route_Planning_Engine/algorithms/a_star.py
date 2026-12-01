import heapq
from algorithms.base import Pathfinder
from algorithms.heuristics import manhattan


class AStar(Pathfinder):
    name = "A*"

    def __init__(self, heuristic=manhattan):
        self.heuristic = heuristic

    def find_path(self, grid, start, goal):
        if start == goal:
            return [start], 0

        open_set = [(0, start)]
        came_from = {}
        g_score = {start: 0}
        nodes_explored = 0

        while open_set:
            _, current = heapq.heappop(open_set)
            nodes_explored += 1

            if current == goal:
                return self._reconstruct(came_from, current), nodes_explored

            for neighbor in grid.neighbors(*current):
                tentative_g = g_score[current] + 1
                if tentative_g < g_score.get(neighbor, float('inf')):
                    came_from[neighbor] = current
                    g_score[neighbor] = tentative_g
                    f = tentative_g + self.heuristic(neighbor, goal)
                    heapq.heappush(open_set, (f, neighbor))

        return [], nodes_explored
