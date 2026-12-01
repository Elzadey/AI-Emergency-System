"""
Decoupled Renderer visualizing simulation world state via camera transformation.
"""
import math
import pygame
from factory_simulator.settings import WINDOW_WIDTH, WINDOW_HEIGHT, COLOR_BG, COLOR_GRID
from factory_simulator.constants import HumanState, LEDMode

class Renderer:
    def __init__(self, surface):
        self.surface = surface
        self.font_sm = pygame.font.SysFont("Consolas", 14)
        self.font_md = pygame.font.SysFont("Trebuchet MS", 16, bold=True)
        self.font_lg = pygame.font.SysFont("Trebuchet MS", 22, bold=True)
        
        self.active_tool = None
        self.show_graph_overlay = False

    def set_active_tool(self, tool_name):
        self.active_tool = tool_name

    def toggle_graph(self):
        self.show_graph_overlay = not self.show_graph_overlay

    def render(self, world, camera, debug_overlay):
        self.surface.fill(COLOR_BG)

        # 1. Background Spatial Grid
        self.draw_grid(camera, world)

        # 2. Rooms (Floors, Type Colors & Labels)
        self.draw_rooms(world, camera, debug_overlay)

        # 2b. Highlight Walkable Corridor Pathways
        self.draw_corridor_paths(world, camera)

        # 3. Storage Racks
        self.draw_storage(world, camera)

        # 4. Industrial Machinery
        self.draw_machines(world, camera)

        # 5. Walls & Exits
        self.draw_walls(world, camera)
        self.draw_exits(world, camera)

        # 6. Doors
        self.draw_doors(world, camera)

        # 7. Navigation Graph Overlay
        if self.show_graph_overlay or debug_overlay.show_graph:
            self.draw_graph(world, camera, debug_overlay)

        # 8. Emergency LED Guidance Strips
        self.draw_leds(world, camera)

        # 9. Sensors & IoT Nodes
        self.draw_sensors(world, camera, debug_overlay)

        # 10. Smoke Field Layer
        self.draw_smoke(world, camera)

        # 11. Dynamic Fire Flames
        self.draw_fire(world, camera)

        # 12. Occupants (Workers & Evacuation Agents)
        self.draw_people(world, camera, debug_overlay)

    def draw_grid(self, camera, world):

        grid_size = 200
        start_x = int((camera.x - (WINDOW_WIDTH / 2.0) / camera.zoom) // grid_size * grid_size)
        end_x = int((camera.x + (WINDOW_WIDTH / 2.0) / camera.zoom) // grid_size * grid_size) + grid_size
        start_y = int((camera.y - (WINDOW_HEIGHT / 2.0) / camera.zoom) // grid_size * grid_size)
        end_y = int((camera.y + (WINDOW_HEIGHT / 2.0) / camera.zoom) // grid_size * grid_size) + grid_size

        for wx in range(start_x, end_x, grid_size):
            sx, _ = camera.world_to_screen((wx, 0))
            if 0 <= sx <= WINDOW_WIDTH:
                pygame.draw.line(self.surface, COLOR_GRID, (sx, 0), (sx, WINDOW_HEIGHT), 1)

        for wy in range(start_y, end_y, grid_size):
            _, sy = camera.world_to_screen((0, wy))
            if 0 <= sy <= WINDOW_HEIGHT:
                pygame.draw.line(self.surface, COLOR_GRID, (0, sy), (WINDOW_WIDTH, sy), 1)

    def draw_rooms(self, world, camera, debug_overlay):
        room_color_map = {
            "manufacturing": (25, 34, 48),
            "assembly": (24, 40, 50),
            "storage": (35, 32, 28),
            "packaging": (28, 42, 38),
            "maintenance": (38, 30, 42),
            "utility": (48, 36, 28),
            "control": (20, 45, 55),
            "office": (26, 38, 45),
            "amenity": (35, 35, 45)
        }

        for room in world.rooms:
            if not camera.is_rect_visible((room.rect.x, room.rect.y, room.rect.w, room.rect.h)):
                continue

            srect = camera.world_rect_to_screen((room.rect.x, room.rect.y, room.rect.w, room.rect.h))
            base_col = room_color_map.get(room.type, (28, 35, 45))

            # Heat tint overlay if temperature is high
            if room.temperature > 30.0:
                heat_ratio = min(1.0, (room.temperature - 30.0) / 200.0)
                r = int(base_col[0] + (200 - base_col[0]) * heat_ratio)
                g = int(base_col[1] * (1.0 - heat_ratio * 0.7))
                b = int(base_col[2] * (1.0 - heat_ratio * 0.7))
                color = (r, g, b)
            else:
                color = base_col

            pygame.draw.rect(self.surface, color, srect)
            pygame.draw.rect(self.surface, (50, 65, 85), srect, 1)

            # Room Label
            if camera.zoom >= 0.2:
                lbl = self.font_md.render(room.name, True, (160, 180, 205))
                self.surface.blit(lbl, (srect.x + 10, srect.y + 10))

    def draw_corridor_paths(self, world, camera):
        """Highlight all walkable corridor pathways and centerlines across the facility."""
        corridors = [
            # Internal Horizontal Corridors (x, y, w, h)
            (100, 1000, 4800, 100),    # North Internal Corridor
            (100, 1900, 4800, 100),    # Central Spine Internal Corridor
            # Internal Vertical Corridors
            (1500, 100, 100, 2400),    # Inter-Hall A-B Gap Corridor
            (3000, 100, 100, 2400),    # Inter-Hall B-Assembly Gap Corridor
        ]

        for c_rect in corridors:
            if camera.is_rect_visible(c_rect):
                srect = camera.world_rect_to_screen(c_rect)
                
                # Fill corridor floor with distinct highlighted shade
                surf = pygame.Surface((srect.w, srect.h), pygame.SRCALPHA)
                surf.fill((16, 42, 64, 150))  # Highlighted cyan-slate corridor floor tint
                self.surface.blit(surf, (srect.x, srect.y))

                # Highlight corridor borders
                pygame.draw.rect(self.surface, (0, 180, 230), srect, max(1, int(2 * camera.zoom)))

                # Draw dashed/solid walking path centerline track
                wx, wy, ww, wh = c_rect
                if ww > wh:
                    cy = wy + wh // 2
                    p1 = camera.world_to_screen((wx, cy))
                    p2 = camera.world_to_screen((wx + ww, cy))
                    pygame.draw.line(self.surface, (0, 240, 190), p1, p2, max(1, int(2 * camera.zoom)))
                else:
                    cx = wx + ww // 2
                    p1 = camera.world_to_screen((cx, wy))
                    p2 = camera.world_to_screen((cx, wy + wh))
                    pygame.draw.line(self.surface, (0, 240, 190), p1, p2, max(1, int(2 * camera.zoom)))

    def draw_walls(self, world, camera):
        for wall in world.walls:
            if not camera.is_rect_visible((wall.rect.x, wall.rect.y, wall.rect.w, wall.rect.h)):
                continue
            srect = camera.world_rect_to_screen((wall.rect.x, wall.rect.y, wall.rect.w, wall.rect.h))
            pygame.draw.rect(self.surface, (100, 115, 130), srect)
            pygame.draw.rect(self.surface, (160, 175, 190), srect, 1)

    def draw_exits(self, world, camera):
        for ex in world.exits:
            srect = camera.world_rect_to_screen((ex.rect.x, ex.rect.y, ex.rect.w, ex.rect.h))
            color = (231, 76, 60) if ex.blocked else (46, 204, 113)
            pygame.draw.rect(self.surface, color, srect)
            if camera.zoom >= 0.25:
                lbl = self.font_sm.render("EXIT", True, (255, 255, 255))
                self.surface.blit(lbl, (srect.centerx - 14, srect.centery - 7))

    def draw_doors(self, world, camera):
        for door in world.doors:
            srect = camera.world_rect_to_screen((door.rect.x, door.rect.y, door.rect.w, door.rect.h))
            color = (46, 204, 113) if door.open else (231, 76, 60)
            pygame.draw.rect(self.surface, color, srect)
            pygame.draw.rect(self.surface, (255, 255, 255), srect, 1)

    def draw_machines(self, world, camera):
        for m in world.machines:
            if not camera.is_rect_visible((m.rect.x, m.rect.y, m.rect.w, m.rect.h)):
                continue
            srect = camera.world_rect_to_screen((m.rect.x, m.rect.y, m.rect.w, m.rect.h))
            color = (180, 60, 60) if m.on_fire else (0, 130, 200)
            pygame.draw.rect(self.surface, color, srect, border_radius=4)
            pygame.draw.rect(self.surface, (100, 200, 255), srect, 1, border_radius=4)

            if camera.zoom >= 0.35:
                txt = self.font_sm.render(m.type, True, (240, 245, 250))
                self.surface.blit(txt, (srect.x + 4, srect.y + 4))

    def draw_storage(self, world, camera):
        for s in world.storage_racks:
            if not camera.is_rect_visible((s.rect.x, s.rect.y, s.rect.w, s.rect.h)):
                continue
            srect = camera.world_rect_to_screen((s.rect.x, s.rect.y, s.rect.w, s.rect.h))
            color = (200, 80, 40) if s.on_fire else (130, 90, 50)
            pygame.draw.rect(self.surface, color, srect)
            pygame.draw.rect(self.surface, (200, 160, 100), srect, 1)

    def draw_sensors(self, world, camera, debug_overlay):
        # Render exactly ONE single dot per sensor position
        all_sensors = world.fire_sensors + world.smoke_sensors + world.temp_sensors
        drawn_positions = set()
        sensor_radius = int(max(3, 5 * camera.zoom))

        for sensor in all_sensors:
            pos_tuple = tuple(sensor.pos)
            if pos_tuple in drawn_positions:
                continue
            drawn_positions.add(pos_tuple)

            sx, sy = camera.world_to_screen(sensor.pos)
            # Unified Amber Gold dot for normal (255, 180, 30), Red when alarm triggered (255, 40, 40)
            color = (255, 40, 40) if getattr(sensor, 'triggered', False) else (255, 180, 30)
            pygame.draw.circle(self.surface, color, (sx, sy), sensor_radius)
            if camera.zoom >= 0.2:
                pygame.draw.circle(self.surface, (20, 25, 35), (sx, sy), sensor_radius, 1)

        for node in world.esp32_nodes:
            sx, sy = camera.world_to_screen(node.pos)
            node_size = int(max(4, 10 * camera.zoom))
            pygame.draw.rect(self.surface, (0, 220, 255), (sx - node_size // 2, sy - node_size // 2, node_size, node_size), border_radius=2)

    def draw_leds(self, world, camera):
        for strip in world.led_strips:
            # Draw direction flow vector track line ONLY for active GREEN or YELLOW safe evacuation routes!
            if strip.mode in (LEDMode.GREEN, LEDMode.YELLOW) and not getattr(strip, 'is_blocked_flow', False) and len(strip.segments) >= 2 and camera.zoom >= 0.2:
                flow_dir = strip.flow_direction
                p_start = camera.world_to_screen(strip.segments[0].pos if flow_dir > 0 else strip.segments[-1].pos)
                p_end = camera.world_to_screen(strip.segments[-1].pos if flow_dir > 0 else strip.segments[0].pos)
                line_color = (0, 255, 150) if strip.mode == LEDMode.GREEN else (255, 200, 0)
                pygame.draw.line(self.surface, line_color, p_start, p_end, int(max(1, 2 * camera.zoom)))


            for seg in strip.segments:
                sx, sy = camera.world_to_screen(seg.pos)
                
                # RED, ORANGE, and OFF lights remain static (no pulse intensity variation)
                if seg.state in (LEDMode.GREEN, LEDMode.YELLOW):
                    pulse_mult = getattr(seg, 'pulse_intensity', 1.0)
                else:
                    pulse_mult = 1.0
                    
                r = int(max(3, 5.0 * camera.zoom * pulse_mult))
                
                # Glowing Halo
                if seg.state != LEDMode.OFF:
                    glow_r = int(r * 2.4)
                    glow_surf = pygame.Surface((glow_r * 2, glow_r * 2), pygame.SRCALPHA)
                    alpha = int(min(220, 130 * pulse_mult))
                    gc = seg.color + (alpha,)
                    pygame.draw.circle(glow_surf, gc, (glow_r, glow_r), glow_r)
                    self.surface.blit(glow_surf, (sx - glow_r, sy - glow_r))

                # Primary Addressable LED Module Circle
                pygame.draw.circle(self.surface, seg.color, (sx, sy), max(2, r))
                if camera.zoom >= 0.2:
                    border_color = (255, 255, 255) if seg.state != LEDMode.OFF else (45, 50, 60)
                    pygame.draw.circle(self.surface, border_color, (sx, sy), max(2, r), 1)



    def draw_graph(self, world, camera, debug_overlay):
        for edge in world.nav_graph.edges:
            p1 = camera.world_to_screen(edge.start_node.pos)
            p2 = camera.world_to_screen(edge.end_node.pos)
            color = (231, 76, 60) if edge.blocked else (52, 152, 219)
            pygame.draw.line(self.surface, color, p1, p2, int(max(1, 2 * camera.zoom)))

        for node in world.nav_graph.nodes.values():
            sx, sy = camera.world_to_screen(node.pos)
            color = (231, 76, 60) if node.blocked else ((46, 204, 113) if node.is_exit else (241, 196, 15))
            pygame.draw.circle(self.surface, color, (sx, sy), int(max(3, 5 * camera.zoom)))

    def draw_smoke(self, world, camera):
        sg = world.smoke_grid
        for r in range(sg.rows):
            for c in range(sg.cols):
                density = sg.density[r, c]
                if density > 0.05:
                    wx = c * sg.cell_size
                    wy = r * sg.cell_size
                    srect = camera.world_rect_to_screen((wx, wy, sg.cell_size, sg.cell_size))
                    
                    alpha = int(min(220, density * 220))
                    smoke_surf = pygame.Surface((srect.w, srect.h), pygame.SRCALPHA)
                    smoke_surf.fill((140, 145, 155, alpha))
                    self.surface.blit(smoke_surf, (srect.x, srect.y))

    def draw_fire(self, world, camera):
        for fire in world.fire_sources:
            sx, sy = camera.world_to_screen((fire.x, fire.y))
            s_radius = int(fire.radius * camera.zoom)

            if s_radius > 2:
                # Fire glow circle
                glow_surf = pygame.Surface((s_radius * 2, s_radius * 2), pygame.SRCALPHA)
                pygame.draw.circle(glow_surf, (255, 80, 0, 160), (s_radius, s_radius), s_radius)
                pygame.draw.circle(glow_surf, (255, 200, 0, 220), (s_radius, s_radius), int(s_radius * 0.6))
                self.surface.blit(glow_surf, (sx - s_radius, sy - s_radius))

    def draw_people(self, world, camera, debug_overlay):
        for person in world.people:
            sx, sy = camera.world_to_screen((person.x, person.y))
            
            # Evacuation Path Line strictly for actively evacuating agents
            if person.state == HumanState.EVACUATING and person.path and person.path_index < len(person.path) and camera.zoom >= 0.2:
                remaining_pts = person.path[person.path_index:]
                points = [camera.world_to_screen((person.x, person.y))] + [camera.world_to_screen(pt) for pt in remaining_pts]
                if len(points) >= 2:
                    pygame.draw.lines(self.surface, (0, 255, 160), False, points, 2)

            # Person Agent Circle
            color = (46, 204, 113) if person.state == HumanState.EVACUATED else ((231, 76, 60) if person.state == HumanState.INJURED else (241, 196, 15))
            r = int(max(4, person.radius * camera.zoom))
            pygame.draw.circle(self.surface, color, (sx, sy), r)
            pygame.draw.circle(self.surface, (255, 255, 255), (sx, sy), r, 1)
