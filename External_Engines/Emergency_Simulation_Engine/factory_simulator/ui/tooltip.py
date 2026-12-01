"""
Dynamic Hover Tooltip overlay with smooth fade-in and fade-out animations.
"""
import pygame
from factory_simulator.settings import WINDOW_WIDTH, WINDOW_HEIGHT

class HoverTooltip:
    def __init__(self):
        self.alpha = 0.0
        self.target_alpha = 0.0
        self.current_title = ""
        self.current_subtitle = ""
        self.current_type = ""
        self.mouse_pos = (0, 0)

    def update(self, dt, world, camera):
        mx, my = pygame.mouse.get_pos()
        self.mouse_pos = (mx, my)

        # Ignore mouse hover over top HUD toolbar
        if my <= 60 or mx >= WINDOW_WIDTH - 20:
            self.target_alpha = 0.0
        else:
            wx, wy = camera.screen_to_world((mx, my))
            obj_type, obj = world.get_entity_at(wx, wy)

            if obj and hasattr(obj, 'get_info'):
                info = obj.get_info()
                self.target_alpha = 240.0
                self.current_type = obj_type
                
                # Title
                if "Name" in info:
                    self.current_title = f"{obj_type.upper()}: {info['Name']}"
                elif "ID" in info:
                    self.current_title = f"{obj_type.upper()}: {info['ID']}"
                elif "Sensor ID" in info:
                    self.current_title = f"SENSOR: {info['Sensor ID']}"
                elif "Node ID" in info:
                    self.current_title = f"ESP32 NODE: {info['Node ID']}"
                else:
                    self.current_title = f"{obj_type.upper()}"

                # Subtitle
                sub_parts = []
                for k in ("Status", "State", "State", "Health", "Temperature", "Type", "Smoke Density"):
                    if k in info:
                        sub_parts.append(f"{k}: {info[k]}")
                self.current_subtitle = " | ".join(sub_parts[:2]) if sub_parts else ""
            else:
                self.target_alpha = 0.0

        # Smooth alpha interpolation (fade in / fade out)
        lerp_speed = 18.0 * dt
        self.alpha += (self.target_alpha - self.alpha) * min(1.0, lerp_speed)

    def draw(self, surface, font, title_font):
        if self.alpha < 3.0 or not self.current_title:
            return

        int_alpha = int(min(240, max(0, self.alpha)))

        # Render Text Surfs
        t_surf = title_font.render(self.current_title, True, (255, 255, 255))
        st_surf = font.render(self.current_subtitle, True, (180, 220, 255)) if self.current_subtitle else None

        tw = t_surf.get_width()
        if st_surf:
            tw = max(tw, st_surf.get_width())
        
        box_w = tw + 24
        box_h = 36 if not st_surf else 54

        # Calculate position near mouse cursor (offset to avoid overlapping cursor)
        bx = self.mouse_pos[0] + 15
        by = self.mouse_pos[1] + 15

        # Keep inside screen boundaries
        if bx + box_w > WINDOW_WIDTH - 10:
            bx = self.mouse_pos[0] - box_w - 10
        if by + box_h > WINDOW_HEIGHT - 10:
            by = self.mouse_pos[1] - box_h - 10

        # Create alpha surface box
        s = pygame.Surface((box_w, box_h), pygame.SRCALPHA)
        s.fill((12, 18, 28, int_alpha))
        
        # Border
        border_col = (0, 180, 255, int_alpha)
        pygame.draw.rect(s, border_col, (0, 0, box_w, box_h), 1, border_radius=6)

        # Blit text onto alpha surface
        t_surf.set_alpha(int_alpha)
        s.blit(t_surf, (12, 8))
        
        if st_surf:
            st_surf.set_alpha(int_alpha)
            s.blit(st_surf, (12, 30))

        surface.blit(s, (bx, by))
