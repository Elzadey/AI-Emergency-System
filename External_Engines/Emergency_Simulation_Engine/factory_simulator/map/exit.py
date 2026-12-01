"""
Exit class representing facility evacuation exit points.
"""
import pygame

class Exit:
    def __init__(self, exit_id, name, pos_tuple, width=120, height=20, assembly_point=(0, 0)):
        self.id = exit_id
        self.name = name
        self.pos = tuple(pos_tuple)
        self.width = width
        self.height = height
        self.assembly_point = tuple(assembly_point)
        self.rect = pygame.Rect(pos_tuple[0], pos_tuple[1], width, height)
        self.blocked = False

    def contains_point(self, x, y):
        return self.rect.collidepoint(x, y)

    def get_info(self):
        return {
            "ID": self.id,
            "Name": self.name,
            "Assembly Point": f"({self.assembly_point[0]}, {self.assembly_point[1]})",
            "Status": "BLOCKED" if self.blocked else "CLEAR & ACTIVE"
        }
