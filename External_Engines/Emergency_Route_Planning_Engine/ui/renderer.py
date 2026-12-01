import pygame
from environment.cell import CellType
from ui import colors
from ui.sprites import SpriteFactory


class GridRenderer:
    """Renders an environment onto a given screen at a given viewport rect."""

    def __init__(self, env, viewport_rect):
        self.env = env
        self.fire_frame = 0
        self.frame_count = 0
        self._configure(viewport_rect)

    def _configure(self, viewport_rect):
        self.viewport = pygame.Rect(viewport_rect)
        cell_w = self.viewport.width // self.env.grid.width
        cell_h = self.viewport.height // self.env.grid.height
        self.cell_size = max(8, min(cell_w, cell_h))
        grid_pixel_w = self.cell_size * self.env.grid.width
        grid_pixel_h = self.cell_size * self.env.grid.height
        self.origin_x = self.viewport.x + (self.viewport.width - grid_pixel_w) // 2
        self.origin_y = self.viewport.y + (self.viewport.height - grid_pixel_h) // 2
        self.sprites = SpriteFactory(self.cell_size)
        font_size = max(10, min(16, self.cell_size // 3))
        self.font = pygame.font.SysFont("Arial", font_size, bold=True)

    def update_animation(self, dt):
        self.frame_count += 1
        if self.frame_count % 8 == 0:
            self.fire_frame = (self.fire_frame + 1) % 6

    def cell_at_pixel(self, mx, my):
        """Convert pixel coords to grid cell. Returns None if outside grid."""
        if not self.viewport.collidepoint(mx, my):
            return None
        cs = self.cell_size
        gx = (mx - self.origin_x) // cs
        gy = (my - self.origin_y) // cs
        if 0 <= gx < self.env.grid.width and 0 <= gy < self.env.grid.height:
            return (gx, gy)
        return None

    def agent_screen_pos(self, agent):
        cs = self.cell_size
        cx = int(self.origin_x + agent.visual_x * cs + cs // 2)
        cy = int(self.origin_y + agent.visual_y * cs + cs // 2)
        return (cx, cy)

    def draw(self, screen, overlay=None):
        pygame.draw.rect(screen, colors.BG_VIEWPORT, self.viewport, border_radius=10)
        cs = self.cell_size
        ox, oy = self.origin_x, self.origin_y
        for y in range(self.env.grid.height):
            for x in range(self.env.grid.width):
                cell = self.env.grid.get(x, y)
                self._draw_cell(screen, cell, ox + x * cs, oy + y * cs)
        self._draw_grid_lines(screen)
        if overlay is not None:
            screen.blit(overlay, (ox, oy))
        self._draw_trails(screen)
        self._draw_agents(screen)

    def _draw_grid_lines(self, screen):
        if self.cell_size < 12:
            return
        cs = self.cell_size
        ox, oy = self.origin_x, self.origin_y
        w = cs * self.env.grid.width
        h = cs * self.env.grid.height
        for x in range(self.env.grid.width + 1):
            px = ox + x * cs
            pygame.draw.line(screen, colors.GRID_LINE, (px, oy), (px, oy + h), 1)
        for y in range(self.env.grid.height + 1):
            py = oy + y * cs
            pygame.draw.line(screen, colors.GRID_LINE, (ox, py), (ox + w, py), 1)

    def _draw_cell(self, screen, cell, px, py):
        if cell == CellType.WALL:
            screen.blit(self.sprites.wall, (px, py))
        elif cell == CellType.FIRE:
            screen.blit(self.sprites.floor, (px, py))
            screen.blit(self.sprites.fire_frames[self.fire_frame], (px, py))
        elif cell == CellType.EXIT:
            screen.blit(self.sprites.exit, (px, py))
        elif cell == CellType.DOOR:
            screen.blit(self.sprites.door, (px, py))
        else:
            screen.blit(self.sprites.floor, (px, py))

    def _draw_trails(self, screen):
        cs = self.cell_size
        ox, oy = self.origin_x, self.origin_y
        trail_r = max(3, cs // 6)
        for agent in self.env.agents:
            if not agent.trail:
                continue
            color = getattr(agent, "color", colors.AGENT)
            outline = tuple(min(255, int(c + 40)) for c in color)
            for (tx, ty) in agent.trail:
                cx = ox + tx * cs + cs // 2
                cy = oy + ty * cs + cs // 2
                pygame.draw.circle(screen, color, (cx, cy), trail_r)
                pygame.draw.circle(screen, outline, (cx, cy), trail_r, 1)

    def _draw_agents(self, screen):
        cs = self.cell_size
        ox, oy = self.origin_x, self.origin_y
        for agent in self.env.agents:
            cx = int(ox + agent.visual_x * cs + cs // 2)
            cy = int(oy + agent.visual_y * cs + cs // 2)
            if agent.evacuated:
                status = "evacuated"
            elif agent.dead:
                status = "dead"
            else:
                status = "alive"
            body_color = getattr(agent, "color", None)
            self.sprites.draw_agent(screen, cx, cy, status, agent.id,
                                    self.font, body_color)


def render_preview(env, surface):
    """Draw a tiny preview of an env onto the given surface (for menu cards)."""
    w, h = surface.get_size()
    cell_w = w // env.grid.width
    cell_h = h // env.grid.height
    cs = max(2, min(cell_w, cell_h))
    grid_w = cs * env.grid.width
    grid_h = cs * env.grid.height
    ox = (w - grid_w) // 2
    oy = (h - grid_h) // 2

    surface.fill(colors.BG_VIEWPORT)
    color_map = {
        CellType.WALL: colors.WALL,
        CellType.FLOOR: colors.FLOOR,
        CellType.DOOR: colors.DOOR,
        CellType.EXIT: colors.EXIT_LIGHT,
        CellType.FIRE: colors.FIRE_MID,
    }
    for y in range(env.grid.height):
        for x in range(env.grid.width):
            cell = env.grid.get(x, y)
            pygame.draw.rect(surface, color_map.get(cell, colors.FLOOR),
                             (ox + x * cs, oy + y * cs, cs, cs))
    for agent in env.agents:
        cx = ox + agent.x * cs + cs // 2
        cy = oy + agent.y * cs + cs // 2
        pygame.draw.circle(surface, colors.AGENT, (cx, cy), max(2, cs // 3))
