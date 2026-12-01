"""
Graph Edge class connecting navigation nodes with dynamic hazard costs.
"""
class Edge:
    def __init__(self, start_node, end_node, base_distance=None):
        self.start_node = start_node
        self.end_node = end_node
        self.distance = base_distance if base_distance is not None else start_node.distance_to(end_node)
        self.blocked = False
        self.flow_direction = 1  # +1: start_node -> end_node, -1: end_node -> start_node

    @property
    def cost(self):
        if self.blocked or self.start_node.blocked or self.end_node.blocked:
            return float('inf')
        return self.distance * (1.0 + self.hazard_cost)

    def update_hazard(self, smoke_grid, fire_sources=None, occupant_density=0):
        """
        Sensor Fusion & Dynamic Weight Calculation:
        Non-binary exponential cost formula combining:
        - Temperature (T, °C above ambient 25°C) -> Exponential growth e^(0.08 * deltaT)
        - Smoke Density (S, 0-1 ratio) -> Quadratic penalty 18.0 * S^2
        - Flame Presence (F) -> Immediate heavy penalty + threshold blocking
        - Occupant Density -> Linear congestion factor to prevent bottlenecking
        """
        import math
        mx = (self.start_node.pos[0] + self.end_node.pos[0]) * 0.5
        my = (self.start_node.pos[1] + self.end_node.pos[1]) * 0.5
        smoke = smoke_grid.get_smoke_at(mx, my)
        temp = smoke_grid.get_temp_at(mx, my)
        
        self.hazard_cost = 0.0
        self.blocked = False
        
        # 1. Hard Cutoff Thresholds (Immediate Danger Zone)
        if smoke > 0.5 or temp > 65.0:
            self.blocked = True
            return

        # 2. Exponential Temperature Weighting: e^(0.08 * (T - 25)) - 1
        delta_temp = max(0.0, temp - 25.0)
        temp_weight = (math.exp(min(4.0, 0.08 * delta_temp)) - 1.0) * 0.15

        # 3. Quadratic Smoke Density Weighting: 18.0 * S^2
        smoke_weight = 18.0 * (smoke ** 2)

        # 4. Flame Proximity Weighting
        flame_weight = 0.0
        if fire_sources:
            for fire in fire_sources:
                dist = math.hypot(mx - fire.x, my - fire.y)
                if dist <= fire.radius + 70.0:
                    self.blocked = True
                    return
                elif dist < fire.radius + 350.0:
                    prox = (fire.radius + 350.0 - dist) / 350.0
                    flame_weight += (prox ** 2) * 25.0

        # 5. Occupant Density Congestion Weighting
        occupant_weight = occupant_density * 0.8

        # Total Sensor Fusion Hazard Weight
        self.hazard_cost = temp_weight + smoke_weight + flame_weight + occupant_weight

