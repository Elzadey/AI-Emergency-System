class Agent:
    def __init__(self, agent_id, x, y):
        self.id = agent_id
        self.x = x
        self.y = y
        self.visual_x = float(x)
        self.visual_y = float(y)
        self.path = []
        self.path_index = 0
        self.evacuated = False
        self.dead = False
        self.steps_taken = 0
        self.replans = 0
        self.color = (60, 130, 220)
        self.trail = []

    @property
    def pos(self):
        return (self.x, self.y)

    def assign_path(self, path):
        self.path = path
        self.path_index = 0
        if path:
            self.replans += 1

    def step_along_path(self):
        if self.evacuated or self.dead:
            return
        if self.path_index < len(self.path) - 1:
            self.trail.append((self.x, self.y))
            self.path_index += 1
            self.x, self.y = self.path[self.path_index]
            self.steps_taken += 1

    def update_visual(self, dt, lerp_speed=8.0):
        factor = min(1.0, dt * lerp_speed)
        self.visual_x += (self.x - self.visual_x) * factor
        self.visual_y += (self.y - self.visual_y) * factor
