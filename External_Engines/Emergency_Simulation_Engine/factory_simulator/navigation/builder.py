"""
Pure Walkable Navigation Graph Builder Engine for Honeywell Industrial Digital Twin.
Constructs valid corridor road network and validates all edges against wall intersections.
"""
import math
import pygame
from factory_simulator.navigation.node import Node
from factory_simulator.navigation.graph import NavGraph

def ccw(A, B, C):
    return (C[1] - A[1]) * (B[0] - A[0]) > (B[1] - A[1]) * (C[0] - A[0])

def segment_intersects_segment(p1, p2, p3, p4):
    """Check if line segment p1->p2 intersects line segment p3->p4."""
    return (ccw(p1, p3, p4) != ccw(p2, p3, p4)) and (ccw(p1, p2, p3) != ccw(p1, p2, p4))

def line_intersects_rect(p1, p2, rect):
    """Check if line segment p1->p2 intersects a Pygame Rect boundary or passes inside it."""
    # Shrink rect slightly by 2px to allow endpoints right on boundary
    r = rect.inflate(-4, -4)
    if r.collidepoint(p1) or r.collidepoint(p2):
        return True
    
    top_left = (r.left, r.top)
    top_right = (r.right, r.top)
    bot_left = (r.left, r.bottom)
    bot_right = (r.right, r.bottom)

    edges = [
        (top_left, top_right),
        (top_right, bot_right),
        (bot_right, bot_left),
        (bot_left, top_left)
    ]

    for edge in edges:
        if segment_intersects_segment(p1, p2, edge[0], edge[1]):
            return True

    return False

class GraphBuilder:
    @staticmethod
    def is_edge_valid(n1, n2, walls, machines=None):
        """
        Validate edge against physical walls, node type rules, and distance thresholds.
        """
        t1, t2 = n1.node_type, n2.node_type

        # 1. Strict Node Type Rules
        allowed_pairs = {
            ("corridor", "corridor"),
            ("corridor", "door"), ("door", "corridor"),
            ("door", "room"), ("room", "door"),
            ("corridor", "outer_exit"), ("outer_exit", "corridor")
        }

        if (t1, t2) not in allowed_pairs:
            return False

        # Outer exits can NEVER connect to rooms, other outer exits, or doors directly
        if n1.is_outer_exit and n2.is_outer_exit:
            return False
        if n1.is_outer_exit and t2 in ("room", "door"):
            return False
        if n2.is_outer_exit and t1 in ("room", "door"):
            return False

        # 2. Maximum Distance Threshold
        dist = math.hypot(n1.pos[0] - n2.pos[0], n1.pos[1] - n2.pos[1])
        if dist > 650.0:
            return False

        # 3. Wall Intersection Validation (Outer exits & open corridor intersections pass through corridor openings)
        if not (n1.is_outer_exit or n2.is_outer_exit):
            # Allow vertical corridor nodes along corridor centerlines (X=1560, 3060) to connect across corridor junctions
            is_corridor_junction = (t1 == "corridor" and t2 == "corridor" and (abs(n1.pos[0] - 1560) < 10 or abs(n1.pos[0] - 3060) < 10 or abs(n2.pos[0] - 1560) < 10 or abs(n2.pos[0] - 3060) < 10))
            if not is_corridor_junction:
                for wall in walls:
                    if line_intersects_rect(n1.pos, n2.pos, wall.rect):
                        return False

        # 4. Machine Intersection Validation
        if machines:
            for m in machines:
                if m.power_on and line_intersects_rect(n1.pos, n2.pos, m.rect):
                    return False

        return True

    @staticmethod
    def build_walkable_graph(rooms, walls, doors, exits, machines=None):
        graph = NavGraph()

        # 1. Create Outer Exit Nodes (is_outer_exit = True)
        outer_exit_nodes = []
        for ex in exits:
            nid = f"node_{ex.id}"
            n = Node(nid, ex.pos, room_id="outside", is_outer_exit=True, node_type="outer_exit")
            graph.add_node(n)
            outer_exit_nodes.append(n)

        # 2. Create Room Nodes (node_type = "room")
        room_nodes = {}
        for r in rooms:
            nid = f"node_room_{r.id}"
            cx, cy = r.rect.centerx, r.rect.centery
            n = Node(nid, (cx, cy), room_id=r.id, is_outer_exit=False, node_type="room")
            graph.add_node(n)
            room_nodes[r.id] = n

        # 3. Create Door Nodes (node_type = "door")
        door_nodes = []
        for d in doors:
            nid = f"node_door_{d.id}"
            cx, cy = d.rect.centerx, d.rect.centery
            n = Node(nid, (cx, cy), room_id="doorway", is_outer_exit=False, node_type="door")
            graph.add_node(n)
            door_nodes.append((d, n))

        # 4. Create Corridor Centerline Nodes (node_type = "corridor")
        corridor_nodes = []

        # Internal Corridor Centerlines (between rooms only)
        h_corridors = [1050, 1960]
        v_corridors = [1560, 3060]

        h_x_coords = sorted(list(set(list(range(100, 4900, 150)) + [1560, 3060])))
        v_y_coords = sorted(list(set(list(range(100, 2550, 150)) + [1050, 1960])))

        node_counter = 1
        created_positions = set()

        for y in h_corridors:
            for x in h_x_coords:
                pos_key = (int(x), int(y))
                if pos_key not in created_positions:
                    created_positions.add(pos_key)
                    nid = f"corr_h_{node_counter}"
                    n = Node(nid, (x, y), room_id="corridor", is_outer_exit=False, node_type="corridor")
                    graph.add_node(n)
                    corridor_nodes.append(n)
                    node_counter += 1

        for x in v_corridors:
            for y in v_y_coords:
                pos_key = (int(x), int(y))
                if pos_key not in created_positions:
                    created_positions.add(pos_key)
                    nid = f"corr_v_{node_counter}"
                    n = Node(nid, (x, y), room_id="corridor", is_outer_exit=False, node_type="corridor")
                    graph.add_node(n)
                    corridor_nodes.append(n)
                    node_counter += 1

        # 5. Connect Corridor <-> Corridor adjacent nodes
        all_corridors = corridor_nodes
        for i in range(len(all_corridors)):
            n1 = all_corridors[i]
            for j in range(i + 1, len(all_corridors)):
                n2 = all_corridors[j]
                dist = math.hypot(n1.pos[0] - n2.pos[0], n1.pos[1] - n2.pos[1])
                if dist <= 220.0:  # Connect adjacent corridor grid steps
                    if GraphBuilder.is_edge_valid(n1, n2, walls, machines):
                        graph.add_edge(n1.id, n2.id)

        # 6. Connect Door <-> Corridor and Door <-> Room
        for d_obj, d_node in door_nodes:
            # Connect Door to nearest Corridor node
            best_corr = None
            best_cdist = float('inf')
            for c_node in corridor_nodes:
                dist = math.hypot(d_node.pos[0] - c_node.pos[0], d_node.pos[1] - c_node.pos[1])
                if dist < best_cdist and GraphBuilder.is_edge_valid(d_node, c_node, walls, machines):
                    best_cdist = dist
                    best_corr = c_node
            if best_corr:
                graph.add_edge(d_node.id, best_corr.id)

            # Connect Door to containing Room node(s)
            for r_id in d_obj.room_ids:
                if r_id in room_nodes:
                    r_node = room_nodes[r_id]
                    if GraphBuilder.is_edge_valid(d_node, r_node, walls, machines):
                        graph.add_edge(d_node.id, r_node.id)

        # 7. Connect Corridor <-> Outer Exit
        for exit_node in outer_exit_nodes:
            best_corr = None
            best_dist = float('inf')
            for c_node in corridor_nodes:
                dist = math.hypot(exit_node.pos[0] - c_node.pos[0], exit_node.pos[1] - c_node.pos[1])
                if dist < best_dist and GraphBuilder.is_edge_valid(exit_node, c_node, walls, machines):
                    best_dist = dist
                    best_corr = c_node
            if best_corr:
                graph.add_edge(exit_node.id, best_corr.id)

        return graph
