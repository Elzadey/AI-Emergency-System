import heapq
from algorithms.base import Pathfinder


class Dijkstra(Pathfinder):
    name = "Dijkstra"

    def find_path(self, grid, start, goal):
        if start == goal:
            return [start], 0

        open_set = [(0, start)]
        came_from = {}
        cost = {start: 0}
        nodes_explored = 0

        while open_set:
            current_cost, current = heapq.heappop(open_set)
            nodes_explored += 1

            if current == goal:
                return self._reconstruct(came_from, current), nodes_explored

            for neighbor in grid.neighbors(*current):
                new_cost = cost[current] + 1
                if new_cost < cost.get(neighbor, float('inf')):
                    cost[neighbor] = new_cost
                    came_from[neighbor] = current
                    heapq.heappush(open_set, (new_cost, neighbor))

        return [], nodes_explored
