"""
Corridor class defining primary pathways.
"""
import pygame

class Corridor:
    def __init__(self, corridor_id, name, rect_tuple):
        self.id = corridor_id
        self.name = name
        self.rect = pygame.Rect(rect_tuple)
        self.temperature = 22.0
        self.smoke_density = 0.0

    def contains_point(self, x, y):
        return self.rect.collidepoint(x, y)
