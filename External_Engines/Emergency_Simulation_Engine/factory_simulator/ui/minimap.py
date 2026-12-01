"""
Radar minimap showing entire facility overview and active camera viewport box.
"""
import pygame
from factory_simulator.settings import WINDOW_WIDTH, WINDOW_HEIGHT

class Minimap:
    def __init__(self, width=220, height=140):
        self.width = width
        self.height = height
        self.rect = pygame.Rect(1400 - width - 20, 900 - height - 20, width, height)

    def draw(self, surface, world, camera):
        sw, sh = surface.get_size()
        self.rect.x = sw - self.width - 20
        self.rect.y = sh - self.height - 20
        # Background box
        s = pygame.Surface((self.width, self.height), pygame.SRCALPHA)
        s.fill((10, 14, 20, 220))
        surface.blit(s, (self.rect.x, self.rect.y))
        pygame.draw.rect(surface, (0, 168, 255), self.rect, 2, border_radius=6)

        scale_x = self.width / float(world.width)
        scale_y = self.height / float(world.height)

        # Draw rooms on minimap
        for room in world.rooms:
            rx = self.rect.x + int(room.rect.x * scale_x)
            ry = self.rect.y + int(room.rect.y * scale_y)
            rw = max(2, int(room.rect.width * scale_x))
            rh = max(2, int(room.rect.height * scale_y))
            color = (180, 50, 50) if room.fire_level > 0.1 else (40, 55, 75)
            pygame.draw.rect(surface, color, (rx, ry, rw, rh))

        # Draw Fire dots
        for fire in world.fire_sources:
            fx = self.rect.x + int(fire.x * scale_x)
            fy = self.rect.y + int(fire.y * scale_y)
            pygame.draw.circle(surface, (255, 60, 0), (fx, fy), 4)

        # Draw People dots
        for person in world.people:
            px = self.rect.x + int(person.x * scale_x)
            py = self.rect.y + int(person.y * scale_y)
            color = (0, 255, 128) if person.state.value == "EVACUATED" else (255, 200, 0)
            pygame.draw.circle(surface, color, (px, py), 2)

        # Draw Camera Viewport Box
        top_left_world = camera.screen_to_world((0, 0))
        bot_right_world = camera.screen_to_world((WINDOW_WIDTH, WINDOW_HEIGHT))
        
        vx = self.rect.x + int(top_left_world[0] * scale_x)
        vy = self.rect.y + int(top_left_world[1] * scale_y)
        vw = int((bot_right_world[0] - top_left_world[0]) * scale_x)
        vh = int((bot_right_world[1] - top_left_world[1]) * scale_y)
        
        view_rect = pygame.Rect(vx, vy, vw, vh).clip(self.rect)
        pygame.draw.rect(surface, (255, 255, 255), view_rect, 1)
