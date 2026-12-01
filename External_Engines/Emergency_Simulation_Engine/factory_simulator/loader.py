"""
JSON Layout Config Loader for Honeywell Industrial Twin.
"""
import os
import sys

# Ensure parent directory is in sys.path when script is executed directly
PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_DIR not in sys.path:
    sys.path.insert(0, PROJECT_DIR)

import json
from factory_simulator.map.room import Room
from factory_simulator.map.wall import Wall
from factory_simulator.map.door import Door
from factory_simulator.map.machinery import Machine
from factory_simulator.map.storage import StorageRack
from factory_simulator.map.exit import Exit
from factory_simulator.entities.fire_sensor import FireSensor
from factory_simulator.entities.smoke_sensor import SmokeSensor
from factory_simulator.entities.temperature_sensor import TemperatureSensor
from factory_simulator.entities.esp32_node import ESP32Node
from factory_simulator.entities.led_strip import LEDStrip
from factory_simulator.entities.person import Person
from factory_simulator.navigation.graph import NavGraph
from factory_simulator.navigation.node import Node
from factory_simulator.constants import LEDMode


class ConfigLoader:
    @staticmethod
    def load_factory(data_dir):
        factory_path = os.path.join(data_dir, "factory.json")
        machines_path = os.path.join(data_dir, "machines.json")
        sensors_path = os.path.join(data_dir, "sensors.json")
        graph_path = os.path.join(data_dir, "graph.json")

        rooms = []
        walls = []
        doors = []
        exits = []
        machines = []
        storage_racks = []
        fire_sensors = []
        smoke_sensors = []
        temp_sensors = []
        esp32_nodes = []
        led_strips = []
        people = []
        nav_graph = NavGraph()


        # 1. Load factory layout (Rooms, Walls, Doors, Exits)
        if os.path.exists(factory_path):
            with open(factory_path, 'r') as f:
                fdata = json.load(f)
                for r in fdata.get("rooms", []):
                    rooms.append(Room(r["id"], r["name"], r["type"], r["rect"], r.get("capacity", 20)))
                for w in fdata.get("walls", []):
                    walls.append(Wall(w["start"], w["end"], w.get("thickness", 14), w.get("material", "concrete"), w.get("fire_resistance", 90)))
                for d in fdata.get("doors", []):
                    doors.append(Door(d["id"], d["pos"], d["width"], d["height"], d.get("open", True), d.get("locked", False), d.get("fire_rating", 60), d.get("room_ids", [])))
                for e in fdata.get("exits", []):
                    exits.append(Exit(e["id"], e["name"], e["pos"], e.get("width", 120), e.get("height", 20), e.get("assembly_point", (0, 0))))

        # 2. Load Machinery & Storage
        if os.path.exists(machines_path):
            with open(machines_path, 'r') as f:
                mdata = json.load(f)
                for m in mdata.get("machines", []):
                    machines.append(Machine(m["id"], m["name"], m["type"], m["rect"], m.get("flammable", True), m.get("power_on", True), m.get("temperature", 30.0), m.get("room", "")))
                for s in mdata.get("storage_racks", []):
                    storage_racks.append(StorageRack(s["id"], s["name"], s["rect"], s.get("material", "steel"), s.get("contents", "Goods"), s.get("flammability", "medium"), s.get("room", "")))

        # 3. Load Sensors, IoT Nodes & LED Strips
        if os.path.exists(sensors_path):
            with open(sensors_path, 'r') as f:
                sdata = json.load(f)
                for fs in sdata.get("fire_sensors", []):
                    fire_sensors.append(FireSensor(fs["id"], fs["pos"], fs.get("room", ""), fs.get("esp32_node", "")))
                for ss in sdata.get("smoke_sensors", []):
                    smoke_sensors.append(SmokeSensor(ss["id"], ss["pos"], ss.get("room", ""), ss.get("esp32_node", "")))
                for ts in sdata.get("temp_sensors", []):
                    temp_sensors.append(TemperatureSensor(ts["id"], ts["pos"], ts.get("room", ""), ts.get("esp32_node", "")))
                for node in sdata.get("esp32_nodes", []):
                    esp32_nodes.append(ESP32Node(node["id"], node["name"], node["pos"], node.get("ip", "192.168.1.100")))
                for ls in sdata.get("led_strips", []):
                    led_mode = LEDMode[ls.get("mode", "OFF")] if ls.get("mode") in LEDMode.__members__ else LEDMode.OFF
                    led_strips.append(LEDStrip(ls["id"], ls.get("corridor", ""), ls["start_pos"], ls["end_pos"], ls.get("spacing", 35), led_mode))

        # 4. Build Pure Walkable Navigation Graph (Validated against Wall Intersections)
        from factory_simulator.navigation.builder import GraphBuilder
        nav_graph = GraphBuilder.build_walkable_graph(rooms, walls, doors, exits, machines)

        # 5. Automatically populate ESP32 Node at EVERY Graph Node / Junction
        esp_pos_set = {tuple(node.pos) for node in esp32_nodes}
        for idx, gnode in enumerate(nav_graph.nodes.values()):
            if tuple(gnode.pos) not in esp_pos_set:
                nid = f"esp_junc_{gnode.id}"
                esp32_nodes.append(ESP32Node(nid, f"ESP32-Junction-{gnode.id}", gnode.pos, f"192.168.1.{100 + idx % 150}"))
                esp_pos_set.add(tuple(gnode.pos))

        # Helper to find nearest ESP32 node
        def find_nearest_esp32(px, py):
            best = None
            best_d = float('inf')
            for en in esp32_nodes:
                d = (en.pos[0] - px)**2 + (en.pos[1] - py)**2
                if d < best_d:
                    best_d = d
                    best = en
            return best.id if best else ""

        # 6. Automatically generate Sensors in every corridor every 10 meters (100 pixels scale)
        # 10 meters = 100 pixels scale (World size 5000x3000)
        corridor_lines = [
            # Horizontal Corridors
            ((150, 1020), (4850, 1020)),
            ((150, 1920), (4850, 1920)),
            ((150, 2500), (4850, 2500)),
            ((150, 120),  (4850, 120)),
            # Vertical Corridors
            ((800, 100),  (800, 2500)),
            ((1520, 100), (1520, 2500)),
            ((2300, 100), (2300, 2500)),
            ((3020, 100), (3020, 2500)),
            ((4000, 100), (4000, 2500))
        ]

        sensor_pos_set = {tuple(s.pos) for s in (fire_sensors + smoke_sensors + temp_sensors)}
        s_count = 1

        import math
        for p1, p2 in corridor_lines:
            dx = p2[0] - p1[0]
            dy = p2[1] - p1[1]
            length = math.hypot(dx, dy)
            step_size = 100  # 10 meters scale = 100 pixels
            steps = int(length // step_size)

            for step in range(steps + 1):
                t = (step * step_size) / length if length > 0 else 0
                sx = int(p1[0] + dx * t)
                sy = int(p1[1] + dy * t)
                pos_key = (sx, sy)

                if pos_key not in sensor_pos_set:
                    nearest_node_id = find_nearest_esp32(sx, sy)
                    
                    # Single sensor node indicating multi-sensor unit (Fire + Smoke + Temp) at (sx, sy)
                    smoke_sensors.append(SmokeSensor(f"ss_corr_{s_count}", (sx, sy), "corridor", nearest_node_id))
                    
                    sensor_pos_set.add(pos_key)
                    s_count += 1

        # 7. Generate Occupant Agents across facility rooms
        p_count = 1
        for room in rooms:
            w_cx, w_cy = room.rect.centerx, room.rect.centery
            offsets = [(-35, -25), (35, 25), (-25, 35), (25, -35)]
            for ox, oy in offsets[:3]:
                px = max(room.rect.x + 25, min(room.rect.right - 25, w_cx + ox))
                py = max(room.rect.y + 25, min(room.rect.bottom - 25, w_cy + oy))
                p = Person(f"p_{p_count}", (px, py), name=f"Worker_{p_count}")
                p.current_room = room.id
                people.append(p)
                p_count += 1

        return {
            "rooms": rooms,
            "walls": walls,
            "doors": doors,
            "exits": exits,
            "machines": machines,
            "storage_racks": storage_racks,
            "fire_sensors": fire_sensors,
            "smoke_sensors": smoke_sensors,
            "temp_sensors": temp_sensors,
            "esp32_nodes": esp32_nodes,
            "led_strips": led_strips,
            "people": people,
            "nav_graph": nav_graph
        }

