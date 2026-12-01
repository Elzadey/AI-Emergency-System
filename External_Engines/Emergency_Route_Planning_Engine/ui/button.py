import pygame
from ui import colors


class Button:
    def __init__(self, rect, text, callback, font=None,
                 bg=None, hover_bg=None, text_color=None):
        self.rect = pygame.Rect(rect)
        self.text = text
        self.callback = callback
        self.font = font or pygame.font.SysFont("Arial", 16, bold=True)
        self.bg = bg or colors.BUTTON
        self.hover_bg = hover_bg or colors.BUTTON_HOVER
        self.text_color = text_color or colors.BUTTON_TEXT
        self.hovered = False
        self.enabled = True

    def handle_event(self, event):
        if not self.enabled:
            return False
        if event.type == pygame.MOUSEMOTION:
            self.hovered = self.rect.collidepoint(event.pos)
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if self.rect.collidepoint(event.pos):
                if self.callback:
                    self.callback()
                return True
        return False

    def draw(self, screen):
        if not self.enabled:
            bg = colors.BUTTON_DISABLED
        elif self.hovered:
            bg = self.hover_bg
        else:
            bg = self.bg
        pygame.draw.rect(screen, bg, self.rect, border_radius=8)
        pygame.draw.rect(screen, (30, 35, 45), self.rect, 2, border_radius=8)
        text_surf = self.font.render(self.text, True, self.text_color)
        text_rect = text_surf.get_rect(center=self.rect.center)
        screen.blit(text_surf, text_rect)


class ToggleButton(Button):
    def __init__(self, *args, active=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.active = active

    def draw(self, screen):
        if not self.enabled:
            bg = colors.BUTTON_DISABLED
            text_color = self.text_color
        elif self.active:
            bg = colors.ACCENT
            text_color = colors.TEXT_DARK
        elif self.hovered:
            bg = self.hover_bg
            text_color = self.text_color
        else:
            bg = self.bg
            text_color = self.text_color
        pygame.draw.rect(screen, bg, self.rect, border_radius=8)
        pygame.draw.rect(screen, (30, 35, 45), self.rect, 2, border_radius=8)
        text_surf = self.font.render(self.text, True, text_color)
        text_rect = text_surf.get_rect(center=self.rect.center)
        screen.blit(text_surf, text_rect)
