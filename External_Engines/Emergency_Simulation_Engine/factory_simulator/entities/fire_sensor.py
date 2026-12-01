"""
FireSensor class.
"""
import math
import pygame
from factory_simulator.constants import SensorType

class FireSensor:
    def __init__(self, sensor_id, pos, room_id="", esp32_node_id=""):
        self.id = sensor_id
        self.type = SensorType.FIRE
        self.pos = tuple(pos)
        self.room_id = room_id
        self.esp32_node_id = esp32_node_id
        self.triggered = False
        self.battery = 98.5
        self.coverage_radius = 350.0  # units
        self.rect = pygame.Rect(pos[0] - 15, pos[1] - 15, 30, 30)

    def contains_point(self, x, y):
        return self.rect.collidepoint(x, y)

    def update(self, dt, world):
        self.battery = max(0.0, self.battery - 0.0001 * dt)
        
        # Check if room has fire OR any active fire source is within coverage radius
        room = world.get_room_by_id(self.room_id)
        room_fire = room and room.fire_level > 0.01

        near_fire = False
        for fire in world.fire_sources:
            dist = math.hypot(self.pos[0] - fire.x, self.pos[1] - fire.y)
            if dist <= fire.radius + self.coverage_radius:
                near_fire = True
                break

        if room_fire or near_fire:
            if not self.triggered:
                self.triggered = True
                world.dispatch_event("SensorTriggered", {
                    "sensor_id": self.id,
                    "type": "Fire Sensor",
                    "room_id": self.room_id
                })
        else:
            self.triggered = False

    def get_info(self):
        return {
            "Sensor ID": self.id,
            "Type": "Optical Flame Sensor",
            "Status": "TRIGGERED - ALARM!" if self.triggered else "NORMAL",
            "Room": self.room_id,
            "Node": self.esp32_node_id,
            "Battery": f"{self.battery:.1f} %"
        }
