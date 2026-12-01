"""
SmokeSensor class.
"""
import math
import pygame
from factory_simulator.constants import SensorType

class SmokeSensor:
    def __init__(self, sensor_id, pos, room_id="", esp32_node_id=""):
        self.id = sensor_id
        self.type = SensorType.SMOKE
        self.pos = tuple(pos)
        self.room_id = room_id
        self.esp32_node_id = esp32_node_id
        self.triggered = False
        self.smoke_value = 0.0
        self.battery = 99.0
        self.coverage_radius = 350.0
        self.rect = pygame.Rect(pos[0] - 15, pos[1] - 15, 30, 30)

    def contains_point(self, x, y):
        return self.rect.collidepoint(x, y)

    def update(self, dt, world):
        self.battery = max(0.0, self.battery - 0.0001 * dt)
        self.smoke_value = world.smoke_grid.get_smoke_at(self.pos[0], self.pos[1])
        
        room = world.get_room_by_id(self.room_id)
        if room and room.smoke_density > 0.01:
            self.smoke_value = max(self.smoke_value, room.smoke_density)

        near_fire = False
        for fire in world.fire_sources:
            dist = math.hypot(self.pos[0] - fire.x, self.pos[1] - fire.y)
            if dist <= fire.radius + self.coverage_radius:
                near_fire = True
                self.smoke_value = max(self.smoke_value, 0.4)
                break

        if self.smoke_value > 0.08 or near_fire:
            if not self.triggered:
                self.triggered = True
                world.dispatch_event("SmokeDetected", {
                    "sensor_id": self.id,
                    "density": self.smoke_value,
                    "room_id": self.room_id
                })
        else:
            self.triggered = False

    def get_info(self):
        return {
            "Sensor ID": self.id,
            "Type": "Photoelectric Smoke Detector",
            "Status": "TRIGGERED!" if self.triggered else "NORMAL",
            "Smoke Density": f"{self.smoke_value * 100:.1f} %",
            "Room": self.room_id,
            "Battery": f"{self.battery:.1f} %"
        }
