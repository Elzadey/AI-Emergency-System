"""
Interactive 2D Camera system supporting pan, zoom, mouse drag, and coordinate transforms.
"""
import pygame
from factory_simulator.settings import (
    WINDOW_WIDTH, WINDOW_HEIGHT, MIN_ZOOM, MAX_ZOOM, DEFAULT_ZOOM, CAMERA_SPEED
)

class Camera:
    def __init__(self, world_width=5000, world_height=3000, window_width=1400, window_height=900):
        self.world_width = world_width
        self.world_height = world_height
        self.window_width = window_width
        self.window_height = window_height
        
        # Camera center in world coordinates
        self.target_x = world_width / 2.0
        self.target_y = world_height / 2.0
        self.x = self.target_x
        self.y = self.target_y
        
        # Zoom factor
        self.zoom = DEFAULT_ZOOM
        self.target_zoom = DEFAULT_ZOOM
        
        # Panning state
        self.is_dragging = False
        self.drag_start_screen = (0, 0)
        self.drag_start_cam = (0, 0)

    def update_window_size(self, w, h):
        self.window_width = w
        self.window_height = h

    def reset(self):
        self.target_x = self.world_width / 2.0
        self.target_y = self.world_height / 2.0
        self.target_zoom = DEFAULT_ZOOM

    def world_to_screen(self, world_pos):
        """Transform world coordinate (wx, wy) to screen pixel coordinate (sx, sy)."""
        wx, wy = world_pos
        sx = (wx - self.x) * self.zoom + self.window_width / 2.0
        sy = (wy - self.y) * self.zoom + self.window_height / 2.0
        return int(sx), int(sy)

    def screen_to_world(self, screen_pos):
        """Transform screen pixel coordinate (sx, sy) to world coordinate (wx, wy)."""
        sx, sy = screen_pos
        wx = (sx - self.window_width / 2.0) / self.zoom + self.x
        wy = (sy - self.window_height / 2.0) / self.zoom + self.y
        return wx, wy

    def world_rect_to_screen(self, world_rect):
        """Transform a Pygame rect in world coords (x, y, w, h) to screen coords."""
        wx, wy, ww, wh = world_rect
        sx, sy = self.world_to_screen((wx, wy))
        sw = int(ww * self.zoom)
        sh = int(wh * self.zoom)
        return pygame.Rect(sx, sy, sw, sh)

    def is_rect_visible(self, world_rect):
        """Check if a world rect overlaps the visible screen viewport."""
        wx, wy, ww, wh = world_rect
        screen_rect = self.world_rect_to_screen(world_rect)
        viewport = pygame.Rect(0, 0, self.window_width, self.window_height)
        return viewport.colliderect(screen_rect)

    def handle_event(self, event):
        """Handle mouse wheel zoom and left/middle/right drag panning events."""
        if event.type == pygame.MOUSEBUTTONDOWN:
            if event.button in (1, 2, 3):  # Left, Middle, or Right click to drag pan
                self.is_dragging = True
                self.has_dragged = False
                self.drag_start_screen = event.pos
                self.drag_start_cam = (self.x, self.y)
        elif event.type == pygame.MOUSEBUTTONUP:
            if event.button in (1, 2, 3):
                self.is_dragging = False

        elif event.type == pygame.MOUSEMOTION and self.is_dragging:
            dx_screen = event.pos[0] - self.drag_start_screen[0]
            dy_screen = event.pos[1] - self.drag_start_screen[1]
            if abs(dx_screen) > 4 or abs(dy_screen) > 4:
                self.has_dragged = True
            
            dx = dx_screen / self.zoom
            dy = dy_screen / self.zoom
            self.target_x = self.drag_start_cam[0] - dx
            self.target_y = self.drag_start_cam[1] - dy

        elif event.type == pygame.MOUSEWHEEL:
            # Smooth zoom toward mouse cursor
            mouse_sx, mouse_sy = pygame.mouse.get_pos()
            world_before = self.screen_to_world((mouse_sx, mouse_sy))
            
            zoom_factor = 1.15 if event.y > 0 else (1.0 / 1.15)
            new_zoom = max(MIN_ZOOM, min(MAX_ZOOM, self.target_zoom * zoom_factor))
            
            self.target_zoom = new_zoom
            # Re-center so mouse points to same world spot
            self.zoom = self.target_zoom
            world_after = self.screen_to_world((mouse_sx, mouse_sy))
            self.target_x += (world_before[0] - world_after[0])
            self.target_y += (world_before[1] - world_after[1])

    def update(self, dt, keys):
        """Update smooth camera interpolation and keyboard WASD movement."""
        speed = CAMERA_SPEED * dt / self.zoom
        if keys[pygame.K_w] or keys[pygame.K_UP]:
            self.target_y -= speed
        if keys[pygame.K_s] or keys[pygame.K_DOWN]:
            self.target_y += speed
        if keys[pygame.K_a] or keys[pygame.K_LEFT]:
            self.target_x -= speed
        if keys[pygame.K_d] or keys[pygame.K_RIGHT]:
            self.target_x += speed

        # Interpolate position and zoom
        lerp_speed = 15.0 * dt
        self.x += (self.target_x - self.x) * min(1.0, lerp_speed)
        self.y += (self.target_y - self.y) * min(1.0, lerp_speed)
        self.zoom += (self.target_zoom - self.zoom) * min(1.0, lerp_speed)
