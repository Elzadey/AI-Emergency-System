"""
A* Pathfinding algorithm on NavGraph topology.
"""
import heapq
import math

def astar_search(nav_graph, start_id, goal_id):
    if start_id not in nav_graph.nodes or goal_id not in nav_graph.nodes:
        return []

    start_node = nav_graph.nodes[start_id]
    goal_node = nav_graph.nodes[goal_id]

    if start_node.blocked or goal_node.blocked:
        return []

    open_set = []
    heapq.heappush(open_set, (0.0, start_id))
    
    came_from = {}
    g_score = {node_id: float('inf') for node_id in nav_graph.nodes}
    g_score[start_id] = 0.0
    
    f_score = {node_id: float('inf') for node_id in nav_graph.nodes}
    f_score[start_id] = heuristic(start_node, goal_node)

    while open_set:
        current_f, current_id = heapq.heappop(open_set)

        if current_id == goal_id:
            # Reconstruct path
            path = [goal_id]
            while current_id in came_from:
                current_id = came_from[current_id]
                path.append(current_id)
            path.reverse()
            return path

        for neighbor_id, edge in nav_graph.adjacency.get(current_id, []):
            if edge.blocked or nav_graph.nodes[neighbor_id].blocked:
                continue

            tentative_g = g_score[current_id] + edge.cost

            if tentative_g < g_score[neighbor_id]:
                came_from[neighbor_id] = current_id
                g_score[neighbor_id] = tentative_g
                f = tentative_g + heuristic(nav_graph.nodes[neighbor_id], goal_node)
                f_score[neighbor_id] = f
                heapq.heappush(open_set, (f, neighbor_id))

    return []  # No path found

def heuristic(n1, n2):
    return math.hypot(n1.pos[0] - n2.pos[0], n1.pos[1] - n2.pos[1])
