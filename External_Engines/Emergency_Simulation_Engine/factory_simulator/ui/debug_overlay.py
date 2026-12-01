"""
Debug overlay displaying FPS, active flags, event logs, and diagnostic indicators.
"""
import pygame
from factory_simulator.settings import WINDOW_HEIGHT

class DebugOverlay:
    def __init__(self):
        self.enabled = False
        self.show_graph = False
        self.show_node_ids = False
        self.show_room_ids = True
        self.show_sensor_coverage = False
        self.show_smoke_values = False
        self.show_temperatures = False
        self.show_paths = True

    def toggle(self):
        self.enabled = not self.enabled

    def draw(self, surface, clock, world, sim_manager, font):
        if not self.enabled:
            return

        # 2. Top-left Debug HUD Panel
        panel = pygame.Rect(20, 70, 280, 200)
        s = pygame.Surface((280, 200), pygame.SRCALPHA)
        s.fill((10, 15, 22, 220))
        surface.blit(s, (20, 70))
        pygame.draw.rect(surface, (0, 168, 255), panel, 1, border_radius=6)

        total_led_segs = sum(len(st.segments) for st in world.led_strips)
        active_led_segs = sum(sum(1 for sg in st.segments if sg.state != "OFF") for st in world.led_strips)

        fps = int(clock.get_fps())
        lines = [
            f"LED GUIDANCE DEBUG (Toggle 'D')",
            f"FPS: {fps} | Speed: {sim_manager.time_scale:.1f}x",
            f"Active LED Modules: {active_led_segs} / {total_led_segs}",
            f"Fire Sources: {len(world.fire_sources)}",
            f"Corridor Graph Nodes: {len(world.nav_graph.nodes)}",
            f"Emergency Mode: {'ACTIVE' if world.emergency_mode else 'NORMAL'}",
            f"Keys: [G] Graph | [S] Smoke | [F] Fire",
            f"      [E] Emergency Guidance System"
        ]

        curr_y = 80
        for line in lines:
            color = (0, 255, 200) if "DEBUG" in line else (220, 230, 240)
            txt = font.render(line, True, color)
            surface.blit(txt, (30, curr_y))
            curr_y += 22
