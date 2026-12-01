"""
Entity Inspector panel displaying selected object attributes.
"""
import pygame
from factory_simulator.settings import WINDOW_WIDTH

class Inspector:
    def __init__(self, width=320, height=400):
        self.width = width
        self.height = height
        self.rect = pygame.Rect(1400 - width - 20, 70, width, height)
        self.selected_type = None
        self.selected_obj = None

    def select(self, obj_type, obj):
        self.selected_type = obj_type
        self.selected_obj = obj

    def clear(self):
        self.selected_type = None
        self.selected_obj = None

    def draw(self, surface, font, title_font):
        if not self.selected_obj or not hasattr(self.selected_obj, 'get_info'):
            return

        sw, sh = surface.get_size()
        self.rect.x = sw - self.width - 20

        # Background panel glassmorphism box
        s = pygame.Surface((self.width, self.height), pygame.SRCALPHA)
        s.fill((16, 22, 32, 220))
        surface.blit(s, (self.rect.x, self.rect.y))
        
        # Border
        pygame.draw.rect(surface, (0, 168, 255), self.rect, 2, border_radius=8)

        # Header
        header = f"INSPECTOR: {self.selected_type.upper()}"
        title_surf = title_font.render(header, True, (0, 200, 255))
        surface.blit(title_surf, (self.rect.x + 15, self.rect.y + 15))
        
        pygame.draw.line(surface, (40, 60, 80), (self.rect.x + 15, self.rect.y + 45), (self.rect.x + self.width - 15, self.rect.y + 45), 1)

        # Content details
        info = self.selected_obj.get_info()
        curr_y = self.rect.y + 55
        for key, val in info.items():
            k_surf = font.render(f"{key}:", True, (160, 175, 190))
            v_surf = font.render(str(val), True, (240, 245, 250))
            surface.blit(k_surf, (self.rect.x + 15, curr_y))
            surface.blit(v_surf, (self.rect.x + 140, curr_y))
            curr_y += 24
            if curr_y > self.rect.bottom - 20:
                break
