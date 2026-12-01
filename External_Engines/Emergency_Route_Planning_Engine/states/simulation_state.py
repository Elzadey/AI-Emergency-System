import pygame
import config
from environment.map_loader import load_map
from environment.environment import Environment
from algorithms.a_star import AStar
from algorithms.bfs import BFS
from algorithms.dijkstra import Dijkstra
from algorithms.greedy import GreedyBestFirst
from algorithms.heuristics import manhattan, euclidean, diagonal
from metrics.logger import MetricsLogger
from ui.renderer import GridRenderer
from ui.button import Button, ToggleButton
from ui import colors


HEURISTICS = {
    "manhattan": manhattan,
    "euclidean": euclidean,
    "diagonal": diagonal,
}


def _build_algorithm(code, heuristic_name="manhattan"):
    h = HEURISTICS.get(heuristic_name, manhattan)
    if code == "astar":
        return AStar(heuristic=h), f"A* ({heuristic_name.capitalize()})"
    if code == "greedy":
        return GreedyBestFirst(heuristic=h), f"Greedy ({heuristic_name.capitalize()})"
    if code == "bfs":
        return BFS(), "BFS"
    if code == "dijkstra":
        return Dijkstra(), "Dijkstra"
    return AStar(heuristic=h), "A*"


class SimulationState:
    def __init__(self, game, map_info, algo_code, heuristic="manhattan"):
        self.game = game
        self.map_info = map_info
        self.algo_code = algo_code
        self.heuristic = heuristic or "manhattan"
        self.algorithm, self.algo_name = _build_algorithm(algo_code, self.heuristic)

        data = load_map(map_info["path"])
        self.env = Environment(data["grid"], data["agents"],
                               data["fire_sources"], data["exits"],
                               name=data["name"])
        self.logger = MetricsLogger()
        self.logger.start_run(self.algo_name, self.env.name)

        palette = colors.AGENT_PALETTE
        for i, agent in enumerate(self.env.agents):
            agent.color = palette[i % len(palette)]

        sw, sh = game.screen.get_size()
        self.viewport_rect = pygame.Rect(20, 80, 860, 480)
        self.panel_rect = pygame.Rect(900, 80, 360, 480)
        self.log_rect = pygame.Rect(20, 580, sw - 40, 80)

        self.title_font = pygame.font.SysFont("Arial", 22, bold=True)
        self.hud_font = pygame.font.SysFont("Arial", 16, bold=True)
        self.panel_font = pygame.font.SysFont("Arial", 13)
        self.panel_bold = pygame.font.SysFont("Arial", 14, bold=True)
        self.small_font = pygame.font.SysFont("Arial", 12)
        self.stats_font = pygame.font.SysFont("Consolas", 16)
        self.caption_font = pygame.font.SysFont("Arial", 13, bold=True)

        self.events = []
        self._status_logged = set()

        for agent in self.env.agents:
            self._plan_agent(agent, initial=True)

        self.renderer = GridRenderer(self.env, self.viewport_rect)

        self.playing = False
        self.speed_multiplier = 1.0
        self.tick_accumulator = 0.0
        self.step_requested = False
        self.finished = False
        self.final_run = None
        self.hovered_agent = None
        self.selected_agent = None
        self.heuristic_overlay_surface = None
        self.overlay_caption = ""

        self._build_buttons()

    def _build_buttons(self):
        sw, sh = self.game.screen.get_size()
        y = sh - 110
        bh = 40
        bfont = pygame.font.SysFont("Arial", 15, bold=True)
        x = 20

        self.play_pause_btn = Button((x, y, 100, bh), "Play",
                                     self._toggle_play, font=bfont)
        x += 110
        self.step_btn = Button((x, y, 100, bh), "Step >",
                               self._step, font=bfont)
        x += 110
        self.restart_btn = Button((x, y, 100, bh), "Restart",
                                  self._restart, font=bfont)
        x += 110 + 20

        self.speed_btns = []
        for label, mult in [("0.5x", 0.5), ("1x", 1.0), ("2x", 2.0), ("4x", 4.0)]:
            btn = ToggleButton((x, y, 60, bh), label,
                               lambda m=mult: self._set_speed(m),
                               font=bfont, active=(mult == 1.0))
            self.speed_btns.append((btn, mult))
            x += 64

        self.menu_btn = Button((sw - 130, y, 110, bh), "< Menu",
                               self._back_to_menu, font=bfont)

    def _plan_agent(self, agent, initial=False):
        old_path = tuple(agent.path)
        path, nodes = self.algorithm.find_path_to_nearest(
            self.env.grid, agent.pos, self.env.exits)
        agent.assign_path(path)
        self.logger.record_planning(nodes, len(path))

        if initial:
            self._log_event(f"[{agent.id}] initial plan ({len(path)} cells)")
        elif tuple(path) != old_path:
            self._log_event(f"[{agent.id}] replanned ({len(path)} cells)")

    def _log_event(self, text):
        self.events.append({"tick": self.env.tick, "text": text})
        if len(self.events) > 100:
            self.events = self.events[-100:]

    def _toggle_play(self):
        if self.finished:
            return
        self.playing = not self.playing
        self.play_pause_btn.text = "Pause" if self.playing else "Play"

    def _step(self):
        if self.finished:
            return
        self.step_requested = True

    def _restart(self):
        self.game.set_state(SimulationState(self.game, self.map_info,
                                            self.algo_code, self.heuristic))

    def _set_speed(self, mult):
        self.speed_multiplier = mult
        for btn, btn_mult in self.speed_btns:
            btn.active = (btn_mult == mult)

    def _back_to_menu(self):
        from states.menu_state import MenuState
        self.game.set_state(MenuState(self.game))

    def _do_sim_tick(self):
        if self.finished:
            return
        new_fires = self.env.update()
        if new_fires:
            self._log_event(f"fire spread to {len(new_fires)} new cell(s)")

        if self.env.tick % config.MOVE_INTERVAL == 0:
            for agent in self.env.agents:
                if agent.evacuated or agent.dead:
                    continue
                if agent.path_index + 1 < len(agent.path):
                    nx, ny = agent.path[agent.path_index + 1]
                    if not self.env.grid.is_walkable(nx, ny):
                        self._plan_agent(agent)
                        continue
                agent.step_along_path()

        if new_fires:
            for agent in self.env.agents:
                if agent.evacuated or agent.dead:
                    continue
                remaining = set(agent.path[agent.path_index:])
                if any(c in remaining for c in new_fires):
                    self._plan_agent(agent)

        for agent in self.env.agents:
            if agent.id in self._status_logged:
                continue
            if agent.evacuated:
                self._log_event(f"[{agent.id}] EVACUATED")
                self._status_logged.add(agent.id)
            elif agent.dead:
                self._log_event(f"[{agent.id}] DEAD (caught by fire)")
                self._status_logged.add(agent.id)

        if self.env.all_done() or self.env.tick >= config.MAX_TICKS:
            self.finished = True
            self.logger.end_run(self.env.stats())
            self.final_run = self.logger.runs[-1]
            self.playing = False
            self.play_pause_btn.text = "Play"
            self.play_pause_btn.enabled = False
            self.step_btn.enabled = False

    def _find_hovered_agent(self, mouse_pos):
        if not self.viewport_rect.collidepoint(mouse_pos):
            return None
        mx, my = mouse_pos
        cs = self.renderer.cell_size
        r = max(8, cs // 3)
        for agent in self.env.agents:
            cx, cy = self.renderer.agent_screen_pos(agent)
            if (mx - cx) ** 2 + (my - cy) ** 2 <= (r + 2) ** 2:
                return agent
        return None

    def _agent_goal(self, agent):
        if not self.env.exits:
            return None
        h_func = HEURISTICS.get(self.heuristic, manhattan)
        return min(self.env.exits, key=lambda e: h_func(agent.pos, e))

    def _build_overlay_for(self, agent):
        if not agent:
            return None
        goal = self._agent_goal(agent)
        if not goal:
            return None
        h_func = HEURISTICS.get(self.heuristic, manhattan)
        cs = self.renderer.cell_size
        w = self.env.grid.width
        H = self.env.grid.height

        overlay = pygame.Surface((cs * w, cs * H), pygame.SRCALPHA)

        values = []
        for y in range(H):
            for x in range(w):
                if not self.env.grid.is_walkable(x, y):
                    continue
                v = h_func((x, y), goal)
                values.append((x, y, v))

        if not values:
            return None

        min_v = min(v[2] for v in values)
        max_v = max(v[2] for v in values)
        v_range = max(0.001, max_v - min_v)

        font_size = max(9, min(16, cs // 3))
        font = pygame.font.SysFont("Arial", font_size, bold=True)

        for x, y, v in values:
            t = (v - min_v) / v_range
            if t < 0.5:
                r = int(60 + t * 2 * 200)
                g = 220
                b = 60
            else:
                r = 240
                g = int(220 - (t - 0.5) * 2 * 200)
                b = 50
            rect = pygame.Rect(x * cs, y * cs, cs, cs)
            pygame.draw.rect(overlay, (r, g, b, 110), rect)
            if cs >= 22:
                if isinstance(v, float) and v != int(v):
                    v_str = f"{v:.1f}"
                else:
                    v_str = str(int(v))
                label = font.render(v_str, True, (20, 20, 30))
                overlay.blit(label, label.get_rect(center=rect.center))

        return overlay

    def _rebuild_heuristic_overlay(self):
        active = self.selected_agent or self.hovered_agent
        self.heuristic_overlay_surface = self._build_overlay_for(active)
        if active:
            goal = self._agent_goal(active)
            mode = "selected" if self.selected_agent else "hovering"
            self.overlay_caption = (
                f"h({self.heuristic.capitalize()}) to exit ({goal[0]}, {goal[1]})  "
                f"-  {mode} {active.id}"
            )
        else:
            self.overlay_caption = ""

    def _dispatch_button_events(self, event):
        handled = False
        if self.play_pause_btn.handle_event(event):
            handled = True
        if self.step_btn.handle_event(event):
            handled = True
        if self.restart_btn.handle_event(event):
            handled = True
        for btn, _ in self.speed_btns:
            if btn.handle_event(event):
                handled = True
        if self.menu_btn.handle_event(event):
            handled = True
        return handled

    def handle_events(self, events):
        for event in events:
            handled = self._dispatch_button_events(event)

            if event.type == pygame.MOUSEMOTION:
                new = self._find_hovered_agent(event.pos)
                if new is not self.hovered_agent:
                    self.hovered_agent = new
                    if not self.selected_agent:
                        self._rebuild_heuristic_overlay()

            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1 and not handled:
                if self.viewport_rect.collidepoint(event.pos):
                    clicked = self._find_hovered_agent(event.pos)
                    if clicked:
                        if self.selected_agent is clicked:
                            self.selected_agent = None
                        else:
                            self.selected_agent = clicked
                    else:
                        self.selected_agent = None
                    self._rebuild_heuristic_overlay()

            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_SPACE:
                    self._toggle_play()
                elif event.key == pygame.K_RIGHT:
                    self._step()
                elif event.key == pygame.K_r:
                    self._restart()
                elif event.key == pygame.K_ESCAPE:
                    self._back_to_menu()

    def update(self, dt):
        moves_per_sec = config.BASE_SIM_TICK_RATE * self.speed_multiplier
        effective_lerp = max(config.AGENT_LERP_SPEED, moves_per_sec * 2.5)
        for agent in self.env.agents:
            agent.update_visual(dt, effective_lerp)
        self.renderer.update_animation(dt)
        if not self.finished:
            if self.playing:
                self.tick_accumulator += dt * config.BASE_SIM_TICK_RATE * self.speed_multiplier
                while self.tick_accumulator >= 1.0:
                    self.tick_accumulator -= 1.0
                    self._do_sim_tick()
            elif self.step_requested:
                self._do_sim_tick()
                self.step_requested = False

    def draw(self, screen):
        screen.fill(colors.BG_DARK)
        self._draw_top_bar(screen)
        self.renderer.draw(screen, overlay=self.heuristic_overlay_surface)
        self._draw_hover_highlight(screen)
        self._draw_overlay_caption(screen)
        self._draw_side_panel(screen)
        self._draw_event_log(screen)
        self._draw_controls_panel(screen)
        if self.finished:
            self._draw_results_overlay(screen)

    def _draw_top_bar(self, screen):
        sw = screen.get_width()
        pygame.draw.rect(screen, colors.BG_PANEL, (0, 0, sw, 60))
        title = self.title_font.render(
            f"{self.env.name}   |   {self.algo_name}", True, colors.TEXT)
        screen.blit(title, (20, 18))
        s = self.env.stats()
        status_text = (f"Tick: {self.env.tick}    "
                       f"Evacuated: {s['evacuated']}/{s['total']}    "
                       f"Dead: {s['dead']}")
        status = self.hud_font.render(status_text, True, colors.TEXT_DIM)
        screen.blit(status, (sw - status.get_width() - 20, 22))

    def _draw_overlay_caption(self, screen):
        if not self.overlay_caption:
            return
        surf = self.caption_font.render(self.overlay_caption, True, colors.TEXT_DARK)
        pad_x, pad_y = 10, 5
        bg_rect = pygame.Rect(
            self.viewport_rect.x + 14, self.viewport_rect.y + 10,
            surf.get_width() + pad_x * 2, surf.get_height() + pad_y * 2,
        )
        pygame.draw.rect(screen, colors.ACCENT, bg_rect, border_radius=6)
        pygame.draw.rect(screen, (40, 40, 50), bg_rect, 2, border_radius=6)
        screen.blit(surf, (bg_rect.x + pad_x, bg_rect.y + pad_y))

    def _draw_hover_highlight(self, screen):
        active = self.selected_agent or self.hovered_agent
        if not active:
            return
        cx, cy = self.renderer.agent_screen_pos(active)
        cs = self.renderer.cell_size
        r = max(8, cs // 3) + 5
        if self.selected_agent is active:
            pygame.draw.circle(screen, colors.ACCENT, (cx, cy), r + 2, 4)
        else:
            pygame.draw.circle(screen, colors.ACCENT, (cx, cy), r, 3)

    def _draw_side_panel(self, screen):
        pygame.draw.rect(screen, colors.BG_PANEL, self.panel_rect, border_radius=10)
        title = self.panel_bold.render("AGENT STATUS", True, colors.ACCENT)
        screen.blit(title, (self.panel_rect.x + 14, self.panel_rect.y + 10))
        n = len(self.env.agents)
        available = self.panel_rect.height - 44
        gap = 4
        card_h = max(36, min(52, (available - (n - 1) * gap) // max(1, n)))
        card_y = self.panel_rect.y + 38
        for agent in self.env.agents:
            self._draw_agent_card(screen, agent, card_y, card_h)
            card_y += card_h + gap
            if card_y > self.panel_rect.bottom - card_h:
                break

    def _draw_agent_card(self, screen, agent, y, h):
        card_rect = pygame.Rect(self.panel_rect.x + 10, y,
                                self.panel_rect.width - 20, h)
        active = self.selected_agent or self.hovered_agent
        is_active = (active is agent)
        bg = colors.BUTTON_HOVER if is_active else (52, 60, 76)
        pygame.draw.rect(screen, bg, card_rect, border_radius=8)
        border = colors.ACCENT if is_active else (30, 35, 45)
        pygame.draw.rect(screen, border, card_rect, 2, border_radius=8)

        if agent.evacuated:
            avatar = colors.AGENT_EVACUATED
            status_text = "EVACUATED"
            status_color = colors.AGENT_EVACUATED
        elif agent.dead:
            avatar = colors.AGENT_DEAD
            status_text = "DEAD"
            status_color = (200, 100, 100)
        else:
            avatar = getattr(agent, "color", colors.AGENT)
            status_text = "ACTIVE"
            status_color = colors.PATH

        avatar_r = min(16, h // 2 - 4)
        avatar_cx = card_rect.x + avatar_r + 6
        avatar_cy = card_rect.y + h // 2
        pygame.draw.circle(screen, avatar, (avatar_cx, avatar_cy), avatar_r)
        pygame.draw.circle(screen, (30, 30, 40), (avatar_cx, avatar_cy), avatar_r, 2)
        id_surf = self.panel_bold.render(agent.id, True, (255, 255, 255))
        screen.blit(id_surf, id_surf.get_rect(center=(avatar_cx, avatar_cy)))

        text_x = avatar_cx + avatar_r + 10
        status_surf = self.small_font.render(status_text, True, status_color)
        screen.blit(status_surf, (text_x, card_rect.y + 4))

        path_remaining = 0
        if agent.path and not agent.evacuated and not agent.dead:
            path_remaining = max(0, len(agent.path) - 1 - agent.path_index)
        stats = f"{agent.steps_taken} steps  -  {agent.replans} replans  -  {path_remaining} left"
        stats_surf = self.panel_font.render(stats, True, colors.TEXT_DIM)
        screen.blit(stats_surf, (text_x, card_rect.y + 20))

    def _draw_event_log(self, screen):
        pygame.draw.rect(screen, colors.BG_PANEL, self.log_rect, border_radius=8)
        title = self.small_font.render("EVENT LOG", True, colors.ACCENT)
        screen.blit(title, (self.log_rect.x + 12, self.log_rect.y + 4))
        recent = self.events[-4:]
        y = self.log_rect.y + 22
        for ev in recent:
            text = f"[t={ev['tick']:>3}] {ev['text']}"
            if len(text) > 180:
                text = text[:178] + "..."
            surf = self.small_font.render(text, True, colors.TEXT_DIM)
            screen.blit(surf, (self.log_rect.x + 14, y))
            y += 14

    def _draw_controls_panel(self, screen):
        sw, sh = screen.get_size()
        panel_y = sh - 130
        pygame.draw.rect(screen, colors.BG_PANEL, (0, panel_y, sw, 130))
        speed_label = self.small_font.render("Speed:", True, colors.TEXT_DIM)
        first_x = self.speed_btns[0][0].rect.x
        screen.blit(speed_label, (first_x, panel_y + 6))
        self.play_pause_btn.draw(screen)
        self.step_btn.draw(screen)
        self.restart_btn.draw(screen)
        for btn, _ in self.speed_btns:
            btn.draw(screen)
        self.menu_btn.draw(screen)
        help_text = ("SPACE = play/pause   |   -> = step   |   "
                     "R = restart   |   ESC = menu   |   "
                     "click an agent to pin heuristic view")
        help_surf = self.small_font.render(help_text, True, colors.TEXT_DIM)
        screen.blit(help_surf, (20, sh - 24))

    def _draw_results_overlay(self, screen):
        sw, sh = screen.get_size()
        overlay = pygame.Surface((sw, sh), pygame.SRCALPHA)
        overlay.fill((0, 0, 0, 170))
        screen.blit(overlay, (0, 0))
        panel_w, panel_h = 520, 340
        panel_rect = pygame.Rect((sw - panel_w) // 2, (sh - panel_h) // 2,
                                 panel_w, panel_h)
        pygame.draw.rect(screen, colors.BG_PANEL, panel_rect, border_radius=14)
        pygame.draw.rect(screen, colors.ACCENT, panel_rect, 3, border_radius=14)
        title = self.title_font.render("Simulation Complete", True, colors.ACCENT)
        screen.blit(title, title.get_rect(centerx=panel_rect.centerx,
                                          top=panel_rect.top + 24))
        r = self.final_run
        lines = [
            f"Algorithm:        {r['algorithm']}",
            f"Survival rate:    {r['survival_rate']*100:.0f}%  ({r['evacuated']}/{r['total']})",
            f"Total ticks:      {self.env.tick}",
            f"Nodes explored:   {r['total_nodes_explored']}",
            f"Total replans:    {r['total_replans']}",
            f"Avg path length:  {r['avg_path_length']:.1f}",
            f"Runtime:          {r['duration']:.3f}s",
        ]
        y = panel_rect.top + 80
        for line in lines:
            surf = self.stats_font.render(line, True, colors.TEXT)
            screen.blit(surf, (panel_rect.left + 60, y))
            y += 30
        hint = self.small_font.render(
            "Press R to retry, ESC to return to menu", True, colors.TEXT_DIM)
        screen.blit(hint, hint.get_rect(centerx=panel_rect.centerx,
                                        bottom=panel_rect.bottom - 14))
