import math
import pygame
from ui import colors


class SpriteFactory:
    """Procedural sprite generator. Creates stylized sprites at startup."""

    def __init__(self, cell_size):
        self.cell_size = cell_size
        cs = cell_size
        self.wall = self._make_wall(cs)
        self.floor = self._make_floor(cs)
        self.exit = self._make_exit(cs)
        self.door = self._make_door(cs)
        self.fire_frames = [self._make_fire(cs, i) for i in range(6)]

    def _make_wall(self, cs):
        surf = pygame.Surface((cs, cs))
        surf.fill(colors.WALL)
        pygame.draw.line(surf, colors.WALL_HIGHLIGHT, (0, 0), (cs - 1, 0), 2)
        pygame.draw.line(surf, colors.WALL_HIGHLIGHT, (0, 0), (0, cs - 1), 2)
        brick_h = max(4, cs // 4)
        for i in range(1, cs // brick_h + 1):
            y = i * brick_h
            if y < cs:
                pygame.draw.line(surf, colors.WALL_LINE, (0, y), (cs, y), 1)
        for row in range(cs // brick_h + 1):
            y = row * brick_h
            offset = (cs // 2) if row % 2 else 0
            pygame.draw.line(surf, colors.WALL_LINE,
                             (offset, y), (offset, min(cs, y + brick_h)), 1)
        return surf

    def _make_floor(self, cs):
        surf = pygame.Surface((cs, cs))
        surf.fill(colors.FLOOR)
        pygame.draw.rect(surf, colors.FLOOR_ALT, (0, 0, cs, cs), 1)
        if cs >= 24:
            pygame.draw.circle(surf, colors.FLOOR_ALT, (cs // 2, cs // 2), 1)
        return surf

    def _make_door(self, cs):
        surf = pygame.Surface((cs, cs))
        surf.fill(colors.FLOOR)
        pad = max(2, cs // 6)
        pygame.draw.rect(surf, colors.DOOR, (pad, pad, cs - 2 * pad, cs - 2 * pad))
        pygame.draw.rect(surf, colors.DOOR_LIGHT, (pad, pad, cs - 2 * pad, cs - 2 * pad), 2)
        if cs >= 20:
            pygame.draw.circle(surf, (235, 220, 100), (cs - pad - 4, cs // 2), 2)
        return surf

    def _make_exit(self, cs):
        surf = pygame.Surface((cs, cs))
        surf.fill(colors.EXIT)
        pad = max(2, cs // 5)
        pygame.draw.rect(surf, colors.EXIT_LIGHT, (pad, pad, cs - 2 * pad, cs - 2 * pad), 2)
        if cs >= 20:
            cx = cs // 2
            arrow_top = cs // 2
            arrow_bot = cs - cs // 4
            pygame.draw.polygon(surf, (255, 255, 255), [
                (cx - cs // 6, arrow_top),
                (cx + cs // 6, arrow_top),
                (cx, arrow_bot),
            ])
        return surf

    def _make_fire(self, cs, frame):
        surf = pygame.Surface((cs, cs), pygame.SRCALPHA)
        cx, cy = cs // 2, cs // 2
        offset = int(math.sin(frame * math.pi / 3) * 2)
        r_outer = max(3, cs // 2 - 2)
        r_mid = max(2, cs // 3)
        r_core = max(1, cs // 5)
        pygame.draw.circle(surf, colors.FIRE_OUTER, (cx, cy + offset), r_outer)
        pygame.draw.circle(surf, colors.FIRE_MID, (cx, cy + offset // 2), r_mid)
        pygame.draw.circle(surf, colors.FIRE_CORE, (cx, cy), r_core)
        if cs >= 24:
            for i in range(3):
                angle = (frame + i) * math.pi / 3
                px = cx + int(math.cos(angle) * cs // 4)
                py = cy + int(math.sin(angle) * cs // 4) - 2
                pygame.draw.circle(surf, colors.FIRE_CORE, (px, py), 2)
        return surf

    def draw_agent(self, surf, cx, cy, status, agent_id, font, body_color=None):
        radius = max(4, self.cell_size // 3)
        if status == "evacuated":
            body = colors.AGENT_EVACUATED
            outline = (40, 130, 70)
        elif status == "dead":
            body = colors.AGENT_DEAD
            outline = (60, 60, 60)
        else:
            body = body_color if body_color else colors.AGENT
            outline = tuple(max(0, int(c * 0.55)) for c in body)
        shadow = pygame.Surface((radius * 2, 8), pygame.SRCALPHA)
        pygame.draw.ellipse(shadow, (0, 0, 0, 90), (0, 0, radius * 2, 8))
        surf.blit(shadow, (cx - radius, cy + radius - 4))
        pygame.draw.circle(surf, body, (cx, cy), radius)
        pygame.draw.circle(surf, outline, (cx, cy), radius, 2)
        if font and self.cell_size >= 24:
            label = font.render(agent_id, True, (255, 255, 255))
            rect = label.get_rect(center=(cx, cy))
            surf.blit(label, rect)
