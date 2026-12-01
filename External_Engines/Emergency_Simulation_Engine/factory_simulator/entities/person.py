"""
Person class representing autonomous occupant agents during normal operation and evacuation.
"""
import math
import pygame
from factory_simulator.constants import HumanState

class Person:
    def __init__(self, person_id, pos, name=None, speed=160.0):
        self.id = person_id
        self.name = name or f"Worker_{person_id}"
        self.x = float(pos[0])
        self.y = float(pos[1])
        self.speed = speed
        self.base_speed = speed
        
        self.state = HumanState.IDLE
        self.health = 100.0
        self.panic_level = 0.0  # 0.0 to 1.0
        
        self.current_room = None
        self.current_node_id = None
        self.target_exit_id = None
        self.path = []  # List of target coordinate tuples or node IDs
        self.path_index = 0
        
        self.radius = 16.0  # Physical size in world space

    def contains_point(self, x, y):
        dist_sq = (self.x - x) ** 2 + (self.y - y) ** 2
        return dist_sq <= self.radius ** 2

    def set_evacuation_path(self, path_coords, target_exit_id=None):
        self.path = path_coords
        self.path_index = 0
        self.target_exit_id = target_exit_id
        if self.health > 20.0:
            self.state = HumanState.EVACUATING
        else:
            self.state = HumanState.INJURED

    def update(self, dt, world):
        if self.state == HumanState.EVACUATED:
            return

        # Check local environmental damage from heat and smoke
        if self.current_room:
            room = world.get_room_by_id(self.current_room)
            if room:
                if room.temperature > 50.0:
                    damage = (room.temperature - 50.0) * 0.2 * dt
                    self.health = max(0.0, self.health - damage)
                    self.panic_level = min(1.0, self.panic_level + 0.1 * dt)
                if room.smoke_density > 0.3:
                    self.health = max(0.0, self.health - room.smoke_density * 5.0 * dt)
                    self.panic_level = min(1.0, self.panic_level + 0.05 * dt)

        if self.health <= 0.0:
            self.state = HumanState.INJURED
            self.speed = 0.0
            return

        # Adjust speed based on health and panic
        self.speed = self.base_speed * (self.health / 100.0) * (1.0 + self.panic_level * 0.3)

        # Move along evacuation path
        if self.state == HumanState.EVACUATING and self.path:
            if self.path_index < len(self.path):
                tx, ty = self.path[self.path_index]
                
                # Check if next waypoint is directly blocked by active fire source
                too_close_to_fire = False
                for fire in world.fire_sources:
                    if math.hypot(tx - fire.x, ty - fire.y) <= fire.radius + 100.0:
                        too_close_to_fire = True
                        break
                
                if too_close_to_fire:
                    # Halt and request immediate reroute away from fire
                    self.panic_level = min(1.0, self.panic_level + 0.2 * dt)
                    world._route_person_for_evacuation(self)
                    return

                dx = tx - self.x
                dy = ty - self.y
                dist = math.hypot(dx, dy)
                
                step = self.speed * dt
                if dist <= step:
                    self.x = tx
                    self.y = ty
                    self.path_index += 1
                    if self.path_index >= len(self.path):
                        # Reached exit outside!
                        self.state = HumanState.EVACUATED
                        self.path = []
                        self.path_index = 0
                        world.dispatch_event("HumanEvacuated", {"person_id": self.id, "exit_id": self.target_exit_id})
                else:
                    self.x += (dx / dist) * step
                    self.y += (dy / dist) * step

    def get_info(self):
        return {
            "ID": self.id,
            "Name": self.name,
            "State": self.state.value,
            "Health": f"{self.health:.1f} %",
            "Panic Level": f"{self.panic_level * 100:.1f} %",
            "Position": f"({int(self.x)}, {int(self.y)})",
            "Target Exit": self.target_exit_id or "None",
            "Path Progress": f"{self.path_index} / {len(self.path)}" if self.path else "No Path"
        }
