"""
Global configuration settings for Honeywell Industrial Digital Twin Simulation.
"""

WINDOW_WIDTH = 1400
WINDOW_HEIGHT = 900
WINDOW_TITLE = "Honeywell Industrial Twin - Dynamic Evacuation & Simulation Engine"
FPS = 60

# Default World Dimensions
DEFAULT_WORLD_WIDTH = 5000
DEFAULT_WORLD_HEIGHT = 3000

# Smoke Simulation Grid
SMOKE_GRID_CELL_SIZE = 100  # 5000x3000 world => 50x30 cells

# Camera Constants
MIN_ZOOM = 0.15
MAX_ZOOM = 3.0
DEFAULT_ZOOM = 0.28
CAMERA_SPEED = 800  # Pixels per second in world space

# Physics & Hazard Constants
ROOM_AMBIENT_TEMP = 22.0  # Celsius
FIRE_MAX_TEMP = 800.0     # Celsius
SMOKE_DIFFUSION_RATE = 0.15
FIRE_SPREAD_RATE = 2.0
CRITICAL_TEMP_THRESHOLD = 70.0  # Pathfinding hazard trigger
CRITICAL_SMOKE_THRESHOLD = 0.4  # Optical density threshold

# Colors (RGB)
COLOR_BG = (18, 22, 28)
COLOR_GRID = (30, 36, 46)
COLOR_WALL = (120, 130, 145)
COLOR_DOOR_OPEN = (46, 204, 113)
COLOR_DOOR_CLOSED = (231, 76, 60)
COLOR_FIRE = (235, 87, 87)
COLOR_SMOKE = (180, 180, 190)
COLOR_LED_GREEN = (0, 255, 128)
COLOR_LED_RED = (255, 40, 40)
COLOR_TEXT = (220, 225, 230)
COLOR_ACCENT = (0, 168, 255)
