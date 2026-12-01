import heapq

def compute_facility_guidance_network(nav_graph):
    """
    Computes precise graph node classifications & dynamic evacuation flow vectors for LED Emergency Guidance:
    - GREEN (Optimal): Primary safe path nodes
    - YELLOW (Alternative): Secondary/caution path nodes
    - RED (Blocked): Impassable / fire cut-off nodes
    - Returns: (optimal_nodes, alternative_nodes, blocked_nodes, next_hop_map)
    - Automatically updates edge.flow_direction (+1 or -1) for animated chasing LED strips.
    """
    exit_nodes = nav_graph.get_exit_nodes()
    if not exit_nodes:
        return set(), set(), set(nav_graph.nodes.keys()), {}

    # Multi-source Reverse Dijkstra from all reachable outer exits
    distances = {node_id: float('inf') for node_id in nav_graph.nodes}
    next_hop = {node_id: None for node_id in nav_graph.nodes}
    pq = []

    for exit_node in exit_nodes:
        if not exit_node.blocked:
            distances[exit_node.id] = 0.0
            next_hop[exit_node.id] = exit_node.id
            heapq.heappush(pq, (0.0, exit_node.id))

    optimal_nodes = set()
    alternative_nodes = set()

    while pq:
        curr_dist, curr_id = heapq.heappop(pq)
        if curr_dist > distances[curr_id]:
            continue

        if curr_dist < float('inf'):
            optimal_nodes.add(curr_id)

        for neighbor_id, edge in nav_graph.adjacency.get(curr_id, []):
            if edge.blocked or nav_graph.nodes[neighbor_id].blocked:
                continue

            new_dist = curr_dist + edge.cost
            if new_dist < distances[neighbor_id]:
                distances[neighbor_id] = new_dist
                next_hop[neighbor_id] = curr_id  # Evacuation flow goes from neighbor_id -> curr_id
                
                # Update Edge Flow Direction for Chasing LEDs
                if edge.start_node.id == neighbor_id and edge.end_node.id == curr_id:
                    edge.flow_direction = 1   # Forward direction
                elif edge.start_node.id == curr_id and edge.end_node.id == neighbor_id:
                    edge.flow_direction = -1  # Reversed direction
                
                heapq.heappush(pq, (new_dist, neighbor_id))
            elif new_dist <= distances[neighbor_id] * 1.4:
                alternative_nodes.add(neighbor_id)

    # Exclude optimal nodes from alternative set
    alternative_nodes = alternative_nodes - optimal_nodes

    # Identify all nodes cut off or blocked by fire
    blocked_nodes = {nid for nid, d in distances.items() if d == float('inf') or nav_graph.nodes[nid].blocked}

    return optimal_nodes, alternative_nodes, blocked_nodes, next_hop

