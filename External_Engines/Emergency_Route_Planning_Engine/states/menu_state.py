import glob
import pygame
from ui import colors
from ui.button import Button
from ui.renderer import render_preview
from environment.map_loader import load_map
from environment.environment import Environment


class MenuState:
    def __init__(self, game):
        self.game = game
        self.title_font = pygame.font.SysFont("Arial", 44, bold=True)
        self.subtitle_font = pygame.font.SysFont("Arial", 22)
        self.card_font = pygame.font.SysFont("Arial", 22, bold=True)
        self.small_font = pygame.font.SysFont("Arial", 14)

        sw = game.screen.get_width()
        map_paths = sorted(glob.glob("maps/*.json"))
        n = max(1, len(map_paths))

        side_margin = 40
        gap = 24
        max_card_w = 320
        available = sw - side_margin - (n - 1) * gap
        card_w = min(max_card_w, available // n)
        preview_w = card_w - 40
        preview_h = int(preview_w * 0.62)
        card_h = preview_h + 110

        self.maps = []
        for path in map_paths:
            try:
                data = load_map(path)
                env = Environment(data["grid"], data["agents"],
                                  data["fire_sources"], data["exits"],
                                  name=data["name"])
                preview = pygame.Surface((preview_w, preview_h))
                render_preview(env, preview)
                self.maps.append({
                    "path": path,
                    "name": data["name"],
                    "agents": len(data["agents"]),
                    "exits": len(data["exits"]),
                    "size": f"{env.grid.width}x{env.grid.height}",
                    "preview": preview,
                })
            except Exception as e:
                print(f"Failed to load {path}: {e}")

        self.cards = []
        if self.maps:
            total_w = len(self.maps) * card_w + (len(self.maps) - 1) * gap
            start_x = (sw - total_w) // 2
            start_y = 220
            for i, m in enumerate(self.maps):
                rect = pygame.Rect(start_x + i * (card_w + gap), start_y,
                                   card_w, card_h)
                self.cards.append({"map": m, "rect": rect, "hovered": False})

        self.quit_button = Button((sw - 130, 20, 110, 40), "Quit",
                                  lambda: self._quit())

    def _quit(self):
        self.game.running = False

    def _select_map(self, map_info):
        from states.algo_state import AlgoState
        self.game.set_state(AlgoState(self.game, map_info))

    def handle_events(self, events):
        for event in events:
            self.quit_button.handle_event(event)
            if event.type == pygame.MOUSEMOTION:
                for card in self.cards:
                    card["hovered"] = card["rect"].collidepoint(event.pos)
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                for card in self.cards:
                    if card["rect"].collidepoint(event.pos):
                        self._select_map(card["map"])
                        return
            elif event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
                self._quit()

    def update(self, dt):
        pass

    def draw(self, screen):
        screen.fill(colors.BG_DARK)
        title = self.title_font.render("SMART EMERGENCY EVACUATION", True, colors.TEXT)
        screen.blit(title, title.get_rect(center=(screen.get_width() // 2, 70)))
        sub = self.subtitle_font.render("AI-Based Pathfinding Simulator", True, colors.TEXT_DIM)
        screen.blit(sub, sub.get_rect(center=(screen.get_width() // 2, 120)))
        inst = self.subtitle_font.render("Choose a building map", True, colors.ACCENT)
        screen.blit(inst, inst.get_rect(center=(screen.get_width() // 2, 175)))
        for card in self.cards:
            self._draw_card(screen, card)
        self.quit_button.draw(screen)

    def _draw_card(self, screen, card):
        rect = card["rect"]
        bg = colors.BUTTON_HOVER if card["hovered"] else colors.BG_PANEL
        border = colors.ACCENT if card["hovered"] else (60, 65, 80)
        pygame.draw.rect(screen, bg, rect, border_radius=12)
        pygame.draw.rect(screen, border, rect, 2, border_radius=12)
        preview = card["map"]["preview"]
        preview_rect = preview.get_rect(centerx=rect.centerx, top=rect.top + 18)
        screen.blit(preview, preview_rect)
        name = self.card_font.render(card["map"]["name"], True, colors.TEXT)
        name_rect = name.get_rect(centerx=rect.centerx, top=preview_rect.bottom + 14)
        screen.blit(name, name_rect)
        m = card["map"]
        stats_text = f"{m['size']}   |   {m['agents']} agents   |   {m['exits']} exits"
        stats = self.small_font.render(stats_text, True, colors.TEXT_DIM)
        screen.blit(stats, stats.get_rect(centerx=rect.centerx, top=name_rect.bottom + 8))
