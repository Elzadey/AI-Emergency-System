"""
Smoke simulation grid handling spatial smoke density diffusion and wall/door blockages.
"""
import numpy as np
from factory_simulator.settings import (
    DEFAULT_WORLD_WIDTH, DEFAULT_WORLD_HEIGHT, SMOKE_GRID_CELL_SIZE, SMOKE_DIFFUSION_RATE
)

class SmokeGrid:
    def __init__(self, world_width=DEFAULT_WORLD_WIDTH, world_height=DEFAULT_WORLD_HEIGHT, cell_size=SMOKE_GRID_CELL_SIZE):
        self.world_width = world_width
        self.world_height = world_height
        self.cell_size = cell_size
        
        self.cols = int(world_width // cell_size)
        self.rows = int(world_height // cell_size)
        
        # Grid layers: density (0.0 to 1.0) and temperature (°C)
        self.density = np.zeros((self.rows, self.cols), dtype=np.float32)
        self.temperature = np.full((self.rows, self.cols), 22.0, dtype=np.float32)
        
        # Mask grid for wall blockages (1.0 = open, 0.0 = solid wall)
        self.passable_mask = np.ones((self.rows, self.cols), dtype=np.float32)

    def set_wall_mask(self, walls, doors):
        """Precompute passable grid mask taking into account walls and door states."""
        self.passable_mask.fill(1.0)
        
        # Mark wall locations as impassable
        for wall in walls:
            if wall.blocks_smoke:
                r1 = max(0, int(wall.rect.top // self.cell_size))
                r2 = min(self.rows - 1, int(wall.rect.bottom // self.cell_size))
                c1 = max(0, int(wall.rect.left // self.cell_size))
                c2 = min(self.cols - 1, int(wall.rect.right // self.cell_size))
                self.passable_mask[r1:r2+1, c1:c2+1] = 0.0
                
        # Re-open doors if open
        for door in doors:
            if door.open:
                r1 = max(0, int(door.rect.top // self.cell_size))
                r2 = min(self.rows - 1, int(door.rect.bottom // self.cell_size))
                c1 = max(0, int(door.rect.left // self.cell_size))
                c2 = min(self.cols - 1, int(door.rect.right // self.cell_size))
                self.passable_mask[r1:r2+1, c1:c2+1] = 1.0

    def add_smoke(self, world_x, world_y, amount=0.5, temp=150.0):
        col = int(world_x // self.cell_size)
        row = int(world_y // self.cell_size)
        if 0 <= col < self.cols and 0 <= row < self.rows:
            self.density[row, col] = min(1.0, self.density[row, col] + amount)
            self.temperature[row, col] = min(800.0, max(self.temperature[row, col], temp))

    def get_smoke_at(self, world_x, world_y):
        col = int(world_x // self.cell_size)
        row = int(world_y // self.cell_size)
        if 0 <= col < self.cols and 0 <= row < self.rows:
            return float(self.density[row, col])
        return 0.0

    def get_temp_at(self, world_x, world_y):
        col = int(world_x // self.cell_size)
        row = int(world_y // self.cell_size)
        if 0 <= col < self.cols and 0 <= row < self.rows:
            return float(self.temperature[row, col])
        return 22.0

    def update(self, dt):
        """Diffuses smoke density across passable adjacent cells."""
        if dt <= 0:
            return
            
        # 4-neighbor Laplacian diffusion
        kernel_diff = np.zeros_like(self.density)
        
        # Up, Down, Left, Right shifts
        padded = np.pad(self.density, 1, mode='edge')
        up = padded[0:-2, 1:-1]
        down = padded[2:, 1:-1]
        left = padded[1:-1, 0:-2]
        right = padded[1:-1, 2:]
        
        neighbor_avg = (up + down + left + right) * 0.25
        diffusion = (neighbor_avg - self.density) * SMOKE_DIFFUSION_RATE * self.passable_mask
        
        self.density = np.clip(self.density + diffusion * dt * 5.0 - 0.002 * dt, 0.0, 1.0)
