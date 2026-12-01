"""
StorageRack class representing warehouse vertical racks and pallet storage.
"""
import pygame

class StorageRack:
    def __init__(self, rack_id, name, rect_tuple, material="steel", contents="Goods", flammability="medium", room_id=""):
        self.id = rack_id
        self.name = name
        self.rect = pygame.Rect(rect_tuple)
        self.material = material
        self.contents = contents
        self.flammability = flammability
        self.room_id = room_id
        self.on_fire = False
        self.damage_level = 0.0

    def update(self, dt):
        if self.on_fire:
            self.damage_level = min(1.0, self.damage_level + 0.08 * dt)

    def contains_point(self, x, y):
        return self.rect.collidepoint(x, y)

    def get_info(self):
        return {
            "ID": self.id,
            "Name": self.name,
            "Rack Type": self.material.replace("_", " ").title(),
            "Contents": self.contents,
            "Flammability": self.flammability.upper(),
            "Status": "IGNITED!" if self.on_fire else ("DESTROYED" if self.damage_level >= 1.0 else "INTACT"),
            "Damage": f"{self.damage_level * 100:.1f} %"
        }
