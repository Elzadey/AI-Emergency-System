"""
Addressable LED Segment and Strip Classes for Honeywell Emergency Guidance System.
LEDs follow corridor centerlines and dynamically illuminate safe evacuation routes.
"""
import math
import pygame
from factory_simulator.constants import LEDMode, LED_COLOR_MAP

class LEDSegment:
    def __init__(self, segment_id, pos, index=0, node_id=None, state=LEDMode.OFF):
        self.id = segment_id
        self.pos = tuple(pos)  # (x, y) world position
        self.index = index
        self.node_id = node_id
        self.state = state
        self.radius = 4.5
        self.pulse_intensity = 1.0
        self.flow_direction = 1   # +1: Low -> High index, -1: High -> Low index
        self.is_static = False

    @property
    def color(self):
        base_col = LED_COLOR_MAP.get(self.state, (60, 65, 75))
        if self.state == LEDMode.OFF:
            return base_col
        # Apply subtle pulse modulation
        r = int(min(255, max(0, base_col[0] * self.pulse_intensity)))
        g = int(min(255, max(0, base_col[1] * self.pulse_intensity)))
        b = int(min(255, max(0, base_col[2] * self.pulse_intensity)))
        return (r, g, b)

    def set_state(self, state):
        self.state = state

class LEDStrip:
    def __init__(self, strip_id, corridor_name, start_pos, end_pos, spacing=35, mode=LEDMode.OFF):
        self.id = strip_id
        self.corridor = corridor_name
        self.start_pos = tuple(start_pos)
        self.end_pos = tuple(end_pos)
        self.spacing = spacing
        self.mode = mode
        
        self.flow_direction = 1  # +1: start -> end, -1: end -> start (REVERSED)
        self.anim_phase = 0.0
        self.anim_speed = 6.0    # Chasing light pulse speed in segments/sec
        self.is_blocked_flow = False
        
        self.segments = []
        self._generate_raw_segments()

    def _generate_raw_segments(self):
        dx = self.end_pos[0] - self.start_pos[0]
        dy = self.end_pos[1] - self.start_pos[1]
        length = math.hypot(dx, dy)
        steps = int(max(1, length // self.spacing))

        for i in range(steps + 1):
            t = i / float(steps)
            x = self.start_pos[0] + dx * t
            y = self.start_pos[1] + dy * t
            seg_id = f"{self.id}_seg_{i}"
            self.segments.append(LEDSegment(seg_id, (x, y), index=i, state=self.mode))

    def update_animation(self, dt, target_flow_dir=None, is_blocked_flow=False):
        if target_flow_dir is not None:
            self.flow_direction = target_flow_dir
        self.is_blocked_flow = is_blocked_flow
            
        self.anim_phase += dt * self.anim_speed
        
        for seg in self.segments:
            # RED, ORANGE, OFF, or static segments STAY STATIC (No moving chasing wave towards red lights)
            if seg.state in (LEDMode.OFF, LEDMode.RED, LEDMode.ORANGE) or seg.is_static or is_blocked_flow:
                seg.pulse_intensity = 1.0
                continue
                
            # Moving chasing wave pattern ONLY for GREEN and YELLOW routes leading AWAY from red lights
            # +1 flow: Low -> High index (relative_pos = seg.index - anim_phase)
            # -1 flow: High -> Low index (relative_pos = seg.index + anim_phase)
            if seg.flow_direction >= 0:
                relative_pos = (seg.index - self.anim_phase) % 4.0
            else:
                relative_pos = (seg.index + self.anim_phase) % 4.0

            if relative_pos < 0:
                relative_pos += 4.0
                
            if relative_pos < 1.5:
                seg.pulse_intensity = 1.4 - (relative_pos * 0.4)
            else:
                seg.pulse_intensity = 0.7




    def filter_walkable_corridors_only(self, walls, doors, rooms, machines=None, storage_racks=None):
        """
        Filter out segments that collide with walls, doorways, rooms, or machinery.
        LEDs exist ONLY along walkable corridor centerlines.
        """
        valid_segs = []
        for seg in self.segments:
            sx, sy = seg.pos
            point = pygame.Rect(sx - 3, sy - 3, 6, 6)

            # 1. Reject if inside any wall core boundary
            inside_wall = False
            for w in walls:
                wall_core = w.rect.inflate(-4, -4)
                if wall_core.width > 0 and wall_core.height > 0 and wall_core.colliderect(point):
                    inside_wall = True
                    break
            if inside_wall:
                continue

            # 2. Reject if inside any door opening
            inside_door = False
            for d in doors:
                if d.rect.colliderect(point):
                    inside_door = True
                    break
            if inside_door:
                continue

            # 3. Reject if inside an enclosed room (except corridors)
            inside_room = False
            for r in rooms:
                if r.rect.collidepoint(sx, sy):
                    inside_room = True
                    break
            if inside_room:
                continue

            # 4. Reject if colliding with machinery
            if machines:
                inside_machine = False
                for m in machines:
                    if m.rect.colliderect(point):
                        inside_machine = True
                        break
                if inside_machine:
                    continue

            valid_segs.append(seg)

        self.segments = valid_segs

    def set_all_state(self, state):
        self.mode = state
        for seg in self.segments:
            seg.set_state(state)

    def get_info(self):
        dir_str = "Forward (Exit East/South)" if self.flow_direction > 0 else "Reversed (Exit West/North)"
        return {
            "ID": self.id,
            "Corridor": self.corridor,
            "Active Mode": self.mode.value if hasattr(self.mode, 'value') else str(self.mode),
            "Flow Direction": dir_str,
            "Addressable LED Modules": len(self.segments),
            "Start Pos": f"({int(self.start_pos[0])}, {int(self.start_pos[1])})",
            "End Pos": f"({int(self.end_pos[0])}, {int(self.end_pos[1])})"
        }

