import pygame
from ui import colors
from ui.button import Button, ToggleButton


class AlgoState:
    ALGOS = [
        ("astar", "A* Search", "Optimal + heuristic-guided (best in practice)", True),
        ("bfs", "Breadth-First Search", "Optimal but explores blindly", False),
        ("dijkstra", "Dijkstra", "Optimal - weighted shortest path", False),
        ("greedy", "Greedy Best-First", "Fast but not optimal - pure heuristic", True),
    ]

    HEURISTIC_OPTIONS = [
        ("Manhattan", "manhattan"),
        ("Euclidean", "euclidean"),
        ("Diagonal", "diagonal"),
    ]

    def __init__(self, game, map_info):
        self.game = game
        self.map_info = map_info
        self.title_font = pygame.font.SysFont("Arial", 36, bold=True)
        self.sub_font = pygame.font.SysFont("Arial", 20)
        self.name_font = pygame.font.SysFont("Arial", 22, bold=True)
        self.desc_font = pygame.font.SysFont("Arial", 14)
        self.chip_font = pygame.font.SysFont("Arial", 12, bold=True)
        self.label_font = pygame.font.SysFont("Arial", 13, bold=True)
        h_btn_font = pygame.font.SysFont("Arial", 12, bold=True)

        card_w, card_h = 460, 160
        gap = 24
        sw = game.screen.get_width()
        start_x = (sw - card_w * 2 - gap) // 2
        start_y = 220

        self.cards = []
        for i, (code, name, desc, uses_h) in enumerate(self.ALGOS):
            row, col = i // 2, i % 2
            rect = pygame.Rect(start_x + col * (card_w + gap),
                               start_y + row * (card_h + gap),
                               card_w, card_h)
            card = {
                "code": code, "name": name, "desc": desc,
                "uses_heuristic": uses_h,
                "selected_heuristic": "manhattan" if uses_h else None,
                "heuristic_btns": [],
                "rect": rect, "hovered": False,
            }
            if uses_h:
                btn_w, btn_h, btn_gap = 90, 28, 8
                btn_y = rect.y + rect.height - btn_h - 18
                btn_x = rect.x + 108
                for label, hcode in self.HEURISTIC_OPTIONS:
                    btn_rect = (btn_x, btn_y, btn_w, btn_h)
                    btn = ToggleButton(
                        btn_rect, label,
                        lambda c=card, h=hcode: self._set_heuristic(c, h),
                        font=h_btn_font, active=(hcode == "manhattan"),
                    )
                    card["heuristic_btns"].append((btn, hcode))
                    btn_x += btn_w + btn_gap
            self.cards.append(card)

        self.back_button = Button((20, 20, 110, 40), "< Back", lambda: self._back())

    def _set_heuristic(self, card, h_code):
        card["selected_heuristic"] = h_code
        for btn, code in card["heuristic_btns"]:
            btn.active = (code == h_code)

    def _back(self):
        from states.menu_state import MenuState
        self.game.set_state(MenuState(self.game))

    def _select_algo(self, code, heuristic=None):
        from states.simulation_state import SimulationState
        self.game.set_state(SimulationState(self.game, self.map_info, code, heuristic))

    def handle_events(self, events):
        for event in events:
            self.back_button.handle_event(event)
            if event.type == pygame.MOUSEMOTION:
                for c in self.cards:
                    c["hovered"] = c["rect"].collidepoint(event.pos)
                    for btn, _ in c["heuristic_btns"]:
                        btn.handle_event(event)
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                consumed = False
                for c in self.cards:
                    for btn, _ in c["heuristic_btns"]:
                        if btn.handle_event(event):
                            consumed = True
                            break
                    if consumed:
                        break
                if not consumed:
                    for c in self.cards:
                        if c["rect"].collidepoint(event.pos):
                            self._select_algo(c["code"], c.get("selected_heuristic"))
                            return
            elif event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
                self._back()
                return

    def update(self, dt):
        pass

    def draw(self, screen):
        screen.fill(colors.BG_DARK)
        title = self.title_font.render(f"Map: {self.map_info['name']}", True, colors.TEXT)
        screen.blit(title, title.get_rect(center=(screen.get_width() // 2, 90)))
        sub = self.sub_font.render("Select a pathfinding algorithm", True, colors.ACCENT)
        screen.blit(sub, sub.get_rect(center=(screen.get_width() // 2, 160)))
        for c in self.cards:
            self._draw_card(screen, c)
        self.back_button.draw(screen)

    def _draw_card(self, screen, card):
        r = card["rect"]
        bg = colors.BUTTON_HOVER if card["hovered"] else colors.BG_PANEL
        border = colors.ACCENT if card["hovered"] else (60, 65, 80)
        pygame.draw.rect(screen, bg, r, border_radius=10)
        pygame.draw.rect(screen, border, r, 2, border_radius=10)
        name = self.name_font.render(card["name"], True, colors.TEXT)
        screen.blit(name, (r.x + 24, r.y + 18))
        desc = self.desc_font.render(card["desc"], True, colors.TEXT_DIM)
        screen.blit(desc, (r.x + 24, r.y + 58))
        code_surf = self.chip_font.render(card["code"].upper(), True, colors.TEXT_DARK)
        chip_w = code_surf.get_width() + 16
        chip_rect = pygame.Rect(r.right - chip_w - 18, r.y + 20, chip_w, 22)
        pygame.draw.rect(screen, colors.ACCENT, chip_rect, border_radius=6)
        screen.blit(code_surf, code_surf.get_rect(center=chip_rect.center))
        if card["uses_heuristic"]:
            label = self.label_font.render("Heuristic:", True, colors.TEXT_DIM)
            first_btn_rect = card["heuristic_btns"][0][0].rect
            screen.blit(label, (r.x + 24, first_btn_rect.y + 7))
            for btn, _ in card["heuristic_btns"]:
                btn.draw(screen)
        else:
            note = self.desc_font.render("(no heuristic used)", True, colors.TEXT_DIM)
            screen.blit(note, (r.x + 24, r.y + r.height - 32))
