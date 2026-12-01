"""
World class managing physical environment and Intelligent Addressable LED Guidance System.
Focuses exclusively on addressable LED emergency guidance and fire hazard simulation.
"""
import math
from factory_simulator.entities.smoke import SmokeGrid
from factory_simulator.events import EventBus
from factory_simulator.entities.fire import FireSource
from factory_simulator.constants import LEDMode
from factory_simulator.navigation.dijkstra import compute_facility_guidance_network

class World:
    def __init__(self, layout_data, world_width=5000, world_height=3000):
        self.width = world_width
        self.height = world_height
        
        self.rooms = layout_data["rooms"]
        self.walls = layout_data["walls"]
        self.doors = layout_data["doors"]
        self.exits = layout_data["exits"]
        self.machines = layout_data["machines"]
        self.storage_racks = layout_data["storage_racks"]
        self.fire_sensors = layout_data["fire_sensors"]
        self.smoke_sensors = layout_data["smoke_sensors"]
        self.temp_sensors = layout_data["temp_sensors"]
        self.esp32_nodes = layout_data["esp32_nodes"]
        self.led_strips = layout_data["led_strips"]
        self.nav_graph = layout_data["nav_graph"]
        
        self.people = layout_data.get("people", [])
        self.fire_sources = []
        self.smoke_grid = SmokeGrid(world_width, world_height)
        self.smoke_grid.set_wall_mask(self.walls, self.doors)
        
        self.event_bus = EventBus()
        self.emergency_mode = False
        self._latest_next_hop = {}
        
        # Link rooms with internal machines/sensors
        self._link_room_entities()

        # Filter LED Strips to remain strictly in walkable corridors (stopping at doorways)
        for strip in self.led_strips:
            strip.filter_walkable_corridors_only(self.walls, self.doors, self.rooms, self.machines, self.storage_racks)
            strip.set_all_state(LEDMode.GREEN)

    def reset(self, layout_data):
        """Reset entire facility state, fires, smoke, and LED guidance strips."""
        self.rooms = layout_data["rooms"]
        self.walls = layout_data["walls"]
        self.doors = layout_data["doors"]
        self.exits = layout_data["exits"]
        self.machines = layout_data["machines"]
        self.storage_racks = layout_data["storage_racks"]
        self.fire_sensors = layout_data["fire_sensors"]
        self.smoke_sensors = layout_data["smoke_sensors"]
        self.temp_sensors = layout_data["temp_sensors"]
        self.esp32_nodes = layout_data["esp32_nodes"]
        self.led_strips = layout_data["led_strips"]
        self.nav_graph = layout_data["nav_graph"]
        self.people = layout_data.get("people", [])
        self.fire_sources = []
        self.smoke_grid = SmokeGrid(self.width, self.height)
        self.smoke_grid.set_wall_mask(self.walls, self.doors)
        if hasattr(self, 'event_bus') and self.event_bus:
            self.event_bus.history.clear()
        else:
            self.event_bus = EventBus()
        self.emergency_mode = False
        self._latest_next_hop = {}
        
        for strip in self.led_strips:
            strip.filter_walkable_corridors_only(self.walls, self.doors, self.rooms, self.machines, self.storage_racks)
            strip.set_all_state(LEDMode.GREEN)

        self._link_room_entities()
        self.nav_graph.update_dynamic_costs(self.smoke_grid, self.fire_sources, self.people)

    def _link_room_entities(self):
        for room in self.rooms:
            room.machines = [m for m in self.machines if room.contains_point(m.rect.centerx, m.rect.centery)]
            room.storage_racks = [s for s in self.storage_racks if room.contains_point(s.rect.centerx, s.rect.centery)]
            room.sensors = [s for s in (self.fire_sensors + self.smoke_sensors + self.temp_sensors) if room.contains_point(s.pos[0], s.pos[1])]

    def dispatch_event(self, event_type, data=None):
        self.event_bus.dispatch(event_type, data)

    def get_room_at(self, x, y):
        for room in self.rooms:
            if room.contains_point(x, y):
                return room
        return None

    def get_room_by_id(self, room_id):
        for room in self.rooms:
            if room.id == room_id:
                return room
        return None

    def get_entity_at(self, x, y):
        # 1. Check Fire Sensors
        for fs in self.fire_sensors:
            if fs.contains_point(x, y):
                return ("FireSensor", fs)

        # 2. Check Smoke Sensors
        for ss in self.smoke_sensors:
            if ss.contains_point(x, y):
                return ("SmokeSensor", ss)

        # 3. Check Temp Sensors
        for ts in self.temp_sensors:
            if ts.contains_point(x, y):
                return ("TempSensor", ts)

        # 4. Check ESP32 Nodes
        for node in self.esp32_nodes:
            if node.contains_point(x, y):
                return ("ESP32Node", node)

        # 5. Check Doors
        for door in self.doors:
            if door.contains_point(x, y):
                return ("Door", door)

        # 6. Check Machines
        for m in self.machines:
            if m.contains_point(x, y):
                return ("Machine", m)

        # 7. Check Storage Racks
        for s in self.storage_racks:
            if s.contains_point(x, y):
                return ("StorageRack", s)

        # 8. Check Exits
        for ex in self.exits:
            if ex.contains_point(x, y):
                return ("Exit", ex)

        # 9. Check Fire Sources
        for fire in self.fire_sources:
            if fire.contains_point(x, y):
                return ("Fire Source", fire)

        # 10. Check People
        for p in self.people:
            if p.contains_point(x, y):
                return ("Person", p)

        # 11. Check Rooms
        room = self.get_room_at(x, y)
        if room:
            return ("Room", room)

        return (None, None)

    def spawn_fire(self, pos):
        fire_id = f"fire_{len(self.fire_sources) + 1}"
        fire = FireSource(fire_id, pos)
        self.fire_sources.append(fire)
        self.dispatch_event("FireStarted", {"fire_id": fire_id, "pos": pos})
        if not self.emergency_mode:
            self.trigger_emergency_evacuation()

    def spawn_smoke(self, pos):
        self.smoke_grid.add_smoke(pos[0], pos[1], amount=0.7, temp=120.0)
        self.dispatch_event("SmokeDetected", {"pos": pos, "density": 0.7})

    def trigger_emergency_evacuation(self):
        self.emergency_mode = True
        self.dispatch_event("EmergencyTriggered", {"message": "EMERGENCY FACILITY GUIDANCE SYSTEM ACTIVATED!"})
        self.update_led_guidance_system(dt=0.016)
        for person in self.people:
            self._route_person_for_evacuation(person)

    def _route_person_for_evacuation(self, person):
        curr_node = self.nav_graph.find_nearest_node(person.x, person.y, self.fire_sources)
        if not curr_node:
            return
        
        path_coords = []
        curr_id = curr_node.id
        visited = set()
        while curr_id and curr_id in self.nav_graph.nodes and curr_id not in visited:
            visited.add(curr_id)
            node = self.nav_graph.nodes[curr_id]
            path_coords.append(node.pos)
            if node.is_exit:
                break
            curr_id = self._latest_next_hop.get(curr_id)
            
        if len(path_coords) >= 1:
            person.set_evacuation_path(path_coords)

    def update_led_guidance_system(self, dt=0.016):
        """
        Dynamically updates every addressable LED segment across facility corridor network:
        - Exponential Sensor Fusion Weight Calculation & Occupant Density Routing
        - Dynamic Dijkstra path computation & Next Hop routing map
        - Instant LED Chasing Direction Reversal (+1 / -1 flow vector)
        - LED States: RED (Danger), ORANGE (Smoke), YELLOW (Alternate), GREEN (Safe Optimal)
        """
        # 1. Update graph hazards & occupant density
        self.nav_graph.update_dynamic_costs(self.smoke_grid, self.fire_sources, self.people)

        # 2. Calculate optimal, alternative & blocked guidance sets + next_hop map
        optimal_nodes, alternative_nodes, blocked_nodes, next_hop = compute_facility_guidance_network(self.nav_graph)
        self._latest_next_hop = next_hop

        for strip in self.led_strips:
            red_indices = set()

            # 1. Evaluate segment LED states first based on environmental hazard and graph routing
            for idx, seg in enumerate(strip.segments):
                sx, sy = seg.pos

                # A. Direct Fire Threat Zone (RED)
                is_fire_danger = False
                for fire in self.fire_sources:
                    dist = math.hypot(sx - fire.x, sy - fire.y)
                    if dist <= fire.radius + 80.0:
                        is_fire_danger = True
                        break

                if is_fire_danger:
                    seg.set_state(LEDMode.RED)
                    red_indices.add(idx)
                    continue

                # B. Smoke / Elevated Temperature Zone (ORANGE)
                smoke = self.smoke_grid.get_smoke_at(sx, sy)
                temp = self.smoke_grid.get_temp_at(sx, sy)
                if smoke > 0.20 or temp > 50.0:
                    seg.set_state(LEDMode.ORANGE)
                    continue

                # C. Guidance Navigation Pathing & Rerouting
                node = self.nav_graph.find_nearest_node_any(sx, sy)
                if node:
                    if node.id in blocked_nodes or node.blocked:
                        seg.set_state(LEDMode.RED)
                        red_indices.add(idx)
                    elif node.id in optimal_nodes or not self.fire_sources:
                        seg.set_state(LEDMode.GREEN)
                    elif node.id in alternative_nodes:
                        seg.set_state(LEDMode.YELLOW)
                    else:
                        seg.set_state(LEDMode.GREEN)
                else:
                    seg.set_state(LEDMode.GREEN)

            # 2. Per-Segment Flow Direction & Red-Light Avoidance
            s_node = self.nav_graph.find_nearest_node_any(strip.start_pos[0], strip.start_pos[1])
            e_node = self.nav_graph.find_nearest_node_any(strip.end_pos[0], strip.end_pos[1])
            
            strip_default_dir = 1
            if s_node and e_node:
                if next_hop.get(s_node.id) == e_node.id:
                    strip_default_dir = 1
                elif next_hop.get(e_node.id) == s_node.id:
                    strip_default_dir = -1

            strip_is_blocked = bool(s_node and e_node and s_node.id in blocked_nodes and e_node.id in blocked_nodes)

            for idx, seg in enumerate(strip.segments):
                if seg.state in (LEDMode.RED, LEDMode.ORANGE, LEDMode.OFF):
                    seg.is_static = True
                    continue

                # Check if moving in +1 (+index) or -1 (-index) leads towards a RED light
                reds_higher = any(r > idx for r in red_indices)
                reds_lower = any(r < idx for r in red_indices)

                if reds_higher and reds_lower:
                    # Trapped between red lights on both sides -> STAY STATIC!
                    seg.is_static = True
                    seg.flow_direction = strip_default_dir
                elif reds_higher:
                    # Red light is to the right (+index) -> MUST FLOW LEFT (-1), AWAY FROM RED!
                    seg.is_static = False
                    seg.flow_direction = -1
                elif reds_lower:
                    # Red light is to the left (-index) -> MUST FLOW RIGHT (+1), AWAY FROM RED!
                    seg.is_static = False
                    seg.flow_direction = 1
                else:
                    # No red lights on this strip -> follow graph next_hop default direction
                    seg.is_static = strip_is_blocked
                    seg.flow_direction = strip_default_dir

            # 3. Determine dominant strip mode
            seg_states = [seg.state for seg in strip.segments]
            if LEDMode.RED in seg_states:
                strip.mode = LEDMode.RED
            elif LEDMode.ORANGE in seg_states:
                strip.mode = LEDMode.ORANGE
            elif LEDMode.YELLOW in seg_states:
                strip.mode = LEDMode.YELLOW
            else:
                strip.mode = LEDMode.GREEN

            # 4. Update strip animation using per-segment flow rules
            strip.update_animation(dt, target_flow_dir=strip_default_dir, is_blocked_flow=strip_is_blocked)





    def update(self, dt):
        # Update passable mask in smoke grid for any door state changes
        self.smoke_grid.set_wall_mask(self.walls, self.doors)

        # 1. Update Smoke Grid
        self.smoke_grid.update(dt)

        # 2. Update Rooms
        for room in self.rooms:
            room.update(dt)

        # 3. Update Fire Sources
        for fire in self.fire_sources:
            fire.update(dt, self)

        # 4. Update Machinery & Racks
        for machine in self.machines:
            machine.update(dt)
        for rack in self.storage_racks:
            rack.update(dt)

        # 5. Update Sensors
        for sensor in (self.fire_sensors + self.smoke_sensors + self.temp_sensors):
            sensor.update(dt, self)

        # 6. Update Occupants (People)
        for person in self.people:
            person.update(dt, self)

        # 7. Dynamically update Addressable LED Guidance System & Animations
        self.update_led_guidance_system(dt)

