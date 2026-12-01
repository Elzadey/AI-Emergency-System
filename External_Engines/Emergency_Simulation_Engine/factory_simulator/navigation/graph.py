"""
NavGraph managing topological facility network and dynamic cost updates.
"""
import math
from factory_simulator.navigation.node import Node
from factory_simulator.navigation.edge import Edge

class NavGraph:
    def __init__(self):
        self.nodes = {}  # node_id -> Node
        self.edges = []  # List of Edge objects
        self.adjacency = {}  # node_id -> list of (neighbor_node_id, Edge)

    def add_node(self, node):
        self.nodes[node.id] = node
        if node.id not in self.adjacency:
            self.adjacency[node.id] = []

    def add_edge(self, id1, id2):
        if id1 in self.nodes and id2 in self.nodes:
            n1 = self.nodes[id1]
            n2 = self.nodes[id2]
            edge = Edge(n1, n2)
            self.edges.append(edge)
            
            if id2 not in n1.neighbors:
                n1.neighbors.append(id2)
            if id1 not in n2.neighbors:
                n2.neighbors.append(id1)
                
            self.adjacency[id1].append((id2, edge))
            self.adjacency[id2].append((id1, edge))

    def find_nearest_node_any(self, world_x, world_y):
        """Find geometrically closest node regardless of blocked status."""
        best_node = None
        best_dist = float('inf')
        for node in self.nodes.values():
            dist = math.hypot(node.pos[0] - world_x, node.pos[1] - world_y)
            if dist < best_dist:
                best_dist = dist
                best_node = node
        return best_node

    def find_nearest_node(self, world_x, world_y, fire_sources=None):
        """Find nearest unblocked node, preferring nodes that move AWAY from fire."""
        best_node = None
        best_dist = float('inf')

        for node in self.nodes.values():
            if node.blocked:
                continue

            dist = math.hypot(node.pos[0] - world_x, node.pos[1] - world_y)

            # If fire sources exist, penalize nodes that are closer to fire than current position
            fire_penalty = 0.0
            if fire_sources:
                for fire in fire_sources:
                    curr_fire_dist = math.hypot(world_x - fire.x, world_y - fire.y)
                    node_fire_dist = math.hypot(node.pos[0] - fire.x, node.pos[1] - fire.y)
                    if node_fire_dist < curr_fire_dist:
                        # Moving towards fire penalty
                        fire_penalty += (curr_fire_dist - node_fire_dist) * 10.0

            total_cost = dist + fire_penalty
            if total_cost < best_dist:
                best_dist = total_cost
                best_node = node

        # Fallback to any node if all unblocked nodes penalize
        if not best_node:
            best_dist = float('inf')
            for node in self.nodes.values():
                dist = math.hypot(node.pos[0] - world_x, node.pos[1] - world_y)
                if dist < best_dist:
                    best_dist = dist
                    best_node = node

        return best_node

    def get_exit_nodes(self):
        return [node for node in self.nodes.values() if node.is_exit and not node.blocked]

    def update_dynamic_costs(self, smoke_grid, fire_sources=None, people=None):
        # 1. Calculate occupant density near edges
        edge_occupant_counts = {id(edge): 0 for edge in self.edges}
        if people:
            for p in people:
                if getattr(p, 'state', None) != None and getattr(p, 'state').name == 'EVACUATED':
                    continue
                px, py = p.x, p.y
                # Find nearest edge
                best_edge = None
                best_dist = 150.0  # max radius in px
                for edge in self.edges:
                    mx = (edge.start_node.pos[0] + edge.end_node.pos[0]) * 0.5
                    my = (edge.start_node.pos[1] + edge.end_node.pos[1]) * 0.5
                    dist = math.hypot(px - mx, py - my)
                    if dist < best_dist:
                        best_dist = dist
                        best_edge = edge
                if best_edge:
                    edge_occupant_counts[id(best_edge)] += 1

        # 2. Update edge sensor fusion hazards
        for edge in self.edges:
            occ_count = edge_occupant_counts.get(id(edge), 0)
            edge.update_hazard(smoke_grid, fire_sources, occupant_density=occ_count)

        # 3. Update node sensor hazards
        for node in self.nodes.values():
            smoke = smoke_grid.get_smoke_at(node.pos[0], node.pos[1])
            temp = smoke_grid.get_temp_at(node.pos[0], node.pos[1])
            node.smoke = smoke
            node.temperature = temp
            
            node.blocked = False
            if smoke > 0.5 or temp > 65.0:
                node.blocked = True
            elif fire_sources:
                for fire in fire_sources:
                    dist = math.hypot(node.pos[0] - fire.x, node.pos[1] - fire.y)
                    if dist <= fire.radius + 80.0:
                        node.blocked = True
                        break

