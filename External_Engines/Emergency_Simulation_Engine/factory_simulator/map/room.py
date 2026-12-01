"""
Room class representing facility zones with environmental metrics.
"""
import pygame
from factory_simulator.settings import ROOM_AMBIENT_TEMP

class Room:
    def __init__(self, room_id, name, room_type, rect_tuple, capacity=20):
        self.id = room_id
        self.name = name
        self.type = room_type
        self.rect = pygame.Rect(rect_tuple)  # world coords (x, y, w, h)
        self.capacity = capacity
        
        # Dynamic Environmental State
        self.temperature = ROOM_AMBIENT_TEMP
        self.smoke_density = 0.0  # 0.0 to 1.0 optical density
        self.fire_level = 0.0     # 0.0 to 1.0 severity
        
        # References attached dynamically
        self.occupants = []
        self.doors = []
        self.machines = []
        self.storage_racks = []
        self.sensors = []

    def contains_point(self, x, y):
        return self.rect.collidepoint(x, y)

    def update(self, dt):
        """Dissipate heat and smoke slowly toward ambient if no active fire source."""
        if self.fire_level > 0.0:
            self.temperature = min(800.0, self.temperature + self.fire_level * 50.0 * dt)
            self.smoke_density = min(1.0, self.smoke_density + self.fire_level * 0.1 * dt)
        else:
            # Ambient cooling & ventilation
            if self.temperature > ROOM_AMBIENT_TEMP:
                self.temperature = max(ROOM_AMBIENT_TEMP, self.temperature - 0.5 * dt)
            if self.smoke_density > 0.0:
                self.smoke_density = max(0.0, self.smoke_density - 0.01 * dt)

    def get_info(self):
        return {
            "ID": self.id,
            "Name": self.name,
            "Type": self.type.capitalize(),
            "Occupants": f"{len(self.occupants)} / {self.capacity}",
            "Temperature": f"{self.temperature:.1f} °C",
            "Smoke Density": f"{self.smoke_density * 100:.1f} %",
            "Fire Level": f"{self.fire_level * 100:.1f} %",
            "Status": "HAZARD - FIRE!" if self.fire_level > 0.1 else ("SMOKE ALERT" if self.smoke_density > 0.2 else "NORMAL")
        }
