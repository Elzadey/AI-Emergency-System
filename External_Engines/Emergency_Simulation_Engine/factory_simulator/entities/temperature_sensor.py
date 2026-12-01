"""
TemperatureSensor class.
"""
import math
import pygame
from factory_simulator.constants import SensorType

class TemperatureSensor:
    def __init__(self, sensor_id, pos, room_id="", esp32_node_id=""):
        self.id = sensor_id
        self.type = SensorType.TEMPERATURE
        self.pos = tuple(pos)
        self.room_id = room_id
        self.esp32_node_id = esp32_node_id
        self.triggered = False
        self.temperature = 22.0
        self.battery = 99.2
        self.rect = pygame.Rect(pos[0] - 15, pos[1] - 15, 30, 30)

    def contains_point(self, x, y):
        return self.rect.collidepoint(x, y)

    def update(self, dt, world):
        self.battery = max(0.0, self.battery - 0.0001 * dt)
        
        base_temp = 22.0
        room = world.get_room_by_id(self.room_id)
        if room:
            base_temp = room.temperature
        else:
            base_temp = world.smoke_grid.get_temp_at(self.pos[0], self.pos[1])

        # Check proximity to active fire sources for direct radiant heat calculation
        max_fire_temp = base_temp
        for fire in world.fire_sources:
            dist = math.hypot(self.pos[0] - fire.x, self.pos[1] - fire.y)
            if dist <= fire.radius + 400.0:
                heat_factor = max(0.0, 1.0 - (dist / (fire.radius + 400.0)))
                radiant = fire.temperature * heat_factor
                max_fire_temp = max(max_fire_temp, radiant)

        self.temperature = max(base_temp, max_fire_temp)

        if self.temperature >= 45.0:
            if not self.triggered:
                self.triggered = True
                world.dispatch_event("SensorTriggered", {
                    "sensor_id": self.id,
                    "type": "Temperature Sensor",
                    "temp": self.temperature,
                    "room_id": self.room_id
                })
        else:
            self.triggered = False

    def get_info(self):
        return {
            "Sensor ID": self.id,
            "Type": "RTD Thermal Sensor",
            "Temperature": f"{self.temperature:.1f} °C",
            "Status": "HIGH TEMP ALERT!" if self.temperature > 50.0 else "NORMAL",
            "Room": self.room_id,
            "Battery": f"{self.battery:.1f} %"
        }
