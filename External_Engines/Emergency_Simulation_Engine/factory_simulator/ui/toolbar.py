"""
Toolbar & Control HUD providing interactive buttons for simulation state control.
"""
import pygame
from factory_simulator.settings import WINDOW_WIDTH

class Button:
    def __init__(self, rect_tuple, text, callback, color=(40, 50, 70), hover_color=(0, 168, 255)):
        self.rect = pygame.Rect(rect_tuple)
        self.text = text
        self.callback = callback
        self.color = color
        self.hover_color = hover_color
        self.is_hovered = False

    def handle_event(self, event):
        if event.type == pygame.MOUSEMOTION:
            self.is_hovered = self.rect.collidepoint(event.pos)
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if self.rect.collidepoint(event.pos):
                self.callback()
                return True
        return False

    def draw(self, surface, font):
        c = self.hover_color if self.is_hovered else self.color
        pygame.draw.rect(surface, c, self.rect, border_radius=6)
        pygame.draw.rect(surface, (100, 120, 140), self.rect, 1, border_radius=6)
        
        txt_surf = font.render(self.text, True, (240, 245, 250))
        txt_rect = txt_surf.get_rect(center=self.rect.center)
        surface.blit(txt_surf, txt_rect)

class Toolbar:
    def __init__(self, sim_manager, world, camera, renderer, reset_callback=None, quit_callback=None):
        self.sim_manager = sim_manager
        self.world = world
        self.camera = camera
        self.renderer = renderer
        self.reset_callback = reset_callback
        self.quit_callback = quit_callback
        
        self.buttons = []
        self.hud_rect = pygame.Rect(0, 0, camera.window_width, 56)
        self._init_buttons()

    def update_window_size(self, w, h):
        self.hud_rect.width = w
        self._init_buttons()

    def _init_buttons(self):
        self.buttons = []
        bx = 20
        by = 12
        bw = 90
        bh = 32
        gap = 10

        # 1. Pause / Play
        self.buttons.append(Button((bx, by, bw, bh), "Pause/Play", lambda: self.sim_manager.toggle_pause()))
        bx += bw + gap

        # 2. Speed 1x
        self.buttons.append(Button((bx, by, 50, bh), "1x", lambda: self.sim_manager.set_time_scale(1.0)))
        bx += 50 + gap

        # 3. Speed 2x
        self.buttons.append(Button((bx, by, 50, bh), "2x", lambda: self.sim_manager.set_time_scale(2.0)))
        bx += 50 + gap

        # 4. Speed 5x
        self.buttons.append(Button((bx, by, 50, bh), "5x", lambda: self.sim_manager.set_time_scale(5.0)))
        bx += 50 + gap + 15

        # 5. Spawn Fire [F]
        self.buttons.append(Button((bx, by, 100, bh), "+ Fire [F]", lambda: self.renderer.set_active_tool("fire"), color=(180, 50, 50)))
        bx += 100 + gap

        # 6. Spawn Smoke [S]
        self.buttons.append(Button((bx, by, 110, bh), "+ Smoke [S]", lambda: self.renderer.set_active_tool("smoke"), color=(100, 100, 120)))
        bx += 110 + gap + 15

        # 8. Trigger Evacuation [E]
        def do_evac():
            self.sim_manager.paused = False
            self.world.trigger_emergency_evacuation()
        self.buttons.append(Button((bx, by, 140, bh), "EVACUATE [E]", do_evac, color=(210, 40, 40), hover_color=(255, 0, 0)))
        bx += 140 + gap

        # 9. Toggle Graph [G]
        self.buttons.append(Button((bx, by, 100, bh), "Graph [G]", lambda: self.renderer.toggle_graph()))
        bx += 100 + gap

        # 10. Reset Full Simulation [R]
        cb = self.reset_callback if self.reset_callback else lambda: self.camera.reset()
        self.buttons.append(Button((bx, by, 90, bh), "Reset [R]", cb))
        bx += 90 + gap

        # 11. Top-Right CLOSE / QUIT Button ('X')
        close_x = max(bx + 20, self.camera.window_width - 110)
        q_cb = self.quit_callback if self.quit_callback else lambda: None
        self.buttons.append(Button((close_x, by, 90, bh), "✕ EXIT", q_cb, color=(180, 30, 30), hover_color=(255, 0, 0)))

    def handle_event(self, event):
        # 1. Handle hover & clicks on toolbar buttons
        for btn in self.buttons:
            if btn.handle_event(event):
                return True
        
        # 2. Block mouse clicks inside top HUD bar from reaching map/world
        if event.type in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP):
            if self.hud_rect.collidepoint(event.pos):
                return True
        return False

    def draw(self, surface, font):
        # Top HUD bar background
        s = pygame.Surface((self.camera.window_width, 56), pygame.SRCALPHA)
        s.fill((14, 18, 24, 240))
        surface.blit(s, (0, 0))
        pygame.draw.line(surface, (0, 168, 255), (0, 55), (self.camera.window_width, 55), 2)

        for btn in self.buttons:
            btn.draw(surface, font)
