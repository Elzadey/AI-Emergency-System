"""
Fire class representing expanding, heat-emitting combustion sources.
"""
import math
import pygame
from factory_simulator.settings import FIRE_MAX_TEMP, FIRE_SPREAD_RATE

class FireSource:
    def __init__(self, fire_id, pos, initial_radius=30.0, intensity=1.0):
        self.id = fire_id
        self.x = float(pos[0])
        self.y = float(pos[1])
        self.radius = float(initial_radius)
        self.max_radius = 450.0
        self.temperature = 400.0  # Celsius
        self.intensity = intensity  # 0.0 to 1.0
        self.spread_rate = FIRE_SPREAD_RATE
        self.fuel = 100.0  # Fuel units
        self.smoke_generation = 0.4  # Smoke units per second

    def contains_point(self, x, y):
        return math.hypot(self.x - x, self.y - y) <= self.radius

    def update(self, dt, world):
        if self.fuel <= 0.0:
            return

        # Fire grows and heats up over time
        if self.radius < self.max_radius:
            self.radius += self.spread_rate * 12.0 * dt
        
        self.temperature = min(FIRE_MAX_TEMP, self.temperature + 20.0 * dt)
        self.fuel = max(0.0, self.fuel - 0.5 * dt)

        # Heat and smoke impact on containing room
        room = world.get_room_at(self.x, self.y)
        if room:
            room.fire_level = min(1.0, room.fire_level + 0.05 * dt)
            room.temperature = min(FIRE_MAX_TEMP, room.temperature + self.intensity * 25.0 * dt)
            room.smoke_density = min(1.0, room.smoke_density + self.smoke_generation * 0.05 * dt)

        # Ignite nearby flammable machines and storage racks
        for machine in world.machines:
            if machine.flammable and not machine.on_fire:
                dist = math.hypot(self.x - machine.rect.centerx, self.y - machine.rect.centery)
                if dist <= self.radius + 50.0:
                    machine.on_fire = True
                    world.dispatch_event("FireStarted", {"source": f"Ignited Machine {machine.id}", "pos": (machine.rect.centerx, machine.rect.centery)})

        for rack in world.storage_racks:
            if not rack.on_fire:
                dist = math.hypot(self.x - rack.rect.centerx, self.y - rack.rect.centery)
                if dist <= self.radius + 60.0:
                    rack.on_fire = True
                    world.dispatch_event("FireStarted", {"source": f"Ignited Rack {rack.id}", "pos": (rack.rect.centerx, rack.rect.centery)})

    def get_info(self):
        return {
            "ID": self.id,
            "Position": f"({int(self.x)}, {int(self.y)})",
            "Radius": f"{int(self.radius)} units",
            "Temperature": f"{self.temperature:.1f} °C",
            "Intensity": f"{self.intensity * 100:.0f} %",
            "Fuel Left": f"{self.fuel:.1f} units"
        }
