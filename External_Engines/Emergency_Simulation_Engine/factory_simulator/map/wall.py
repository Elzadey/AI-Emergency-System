"""
Wall class representing physical facility barriers.
"""
import pygame

class Wall:
    def __init__(self, start_point, end_point, thickness=14, material="concrete", fire_resistance=90):
        self.start_point = tuple(start_point)
        self.end_point = tuple(end_point)
        self.thickness = thickness
        self.material = material
        self.fire_resistance = fire_resistance  # minutes rating
        self.blocks_movement = True
        self.blocks_smoke = True
        
        # Calculate bounding rect in world coordinates for collision & drawing
        x1, y1 = self.start_point
        x2, y2 = self.end_point
        left = min(x1, x2) - thickness / 2.0
        top = min(y1, y2) - thickness / 2.0
        width = abs(x2 - x1) + thickness
        height = abs(y2 - y1) + thickness
        self.rect = pygame.Rect(left, top, width, height)

    def contains_point(self, x, y):
        return self.rect.collidepoint(x, y)

    def get_info(self):
        return {
            "Material": self.material.replace("_", " ").title(),
            "Thickness": f"{self.thickness} cm",
            "Fire Rating": f"{self.fire_resistance} min",
            "Blocks Smoke": "Yes" if self.blocks_smoke else "No"
        }
