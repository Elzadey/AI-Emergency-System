"""
SimulationManager running physics, environmental hazard updates, event handling, and timestep scaling.
"""

class SimulationManager:
    def __init__(self, world):
        self.world = world
        self.paused = False
        self.time_scale = 1.0  # 1x, 2x, 5x speed
        self.elapsed_time = 0.0
        self.frame_count = 0

    def toggle_pause(self):
        self.paused = not self.paused

    def set_time_scale(self, scale):
        self.time_scale = scale

    def reset(self):
        self.paused = False
        self.time_scale = 1.0
        self.elapsed_time = 0.0
        self.frame_count = 0

    def update(self, dt):
        if self.paused:
            return

        sim_dt = dt * self.time_scale
        self.elapsed_time += sim_dt
        self.frame_count += 1

        # Step simulation world
        self.world.update(sim_dt)
