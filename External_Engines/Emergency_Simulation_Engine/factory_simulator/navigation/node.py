"""
Graph Node class for spatial topological navigation.
"""
import math

class Node:
    def __init__(self, node_id, pos, room_id="corridor", is_outer_exit=False, node_type="corridor"):
        self.id = node_id
        self.pos = tuple(pos)  # (x, y) world position
        self.room_id = room_id
        self.is_outer_exit = is_outer_exit
        self.is_exit = is_outer_exit  # Alias for backward compatibility
        self.node_type = node_type    # "corridor", "room", "door", "outer_exit"
        
        self.temperature = 22.0
        self.smoke = 0.0
        self.blocked = False
        self.safe = True
        self.visited = False
        
        self.neighbors = []  # List of connected Node IDs

    def distance_to(self, other_node):
        return math.hypot(self.pos[0] - other_node.pos[0], self.pos[1] - other_node.pos[1])

    def get_info(self):
        return {
            "Node ID": self.id,
            "Position": f"({int(self.pos[0])}, {int(self.pos[1])})",
            "Room": self.room_id,
            "Is Exit": "YES" if self.is_exit else "No",
            "Blocked": "YES" if self.blocked else "No",
            "Neighbors": len(self.neighbors),
            "Temp / Smoke": f"{self.temperature:.1f}°C / {self.smoke*100:.0f}%"
        }
