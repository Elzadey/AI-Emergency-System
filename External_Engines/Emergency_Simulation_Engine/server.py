"""
Honeywell Safety Command Center - Real-Time Backend API Server
Provides live REST & Telemetry endpoints for the React Command Center Frontend.
Shares Pygame Digital Twin World state & terminal EventBus logs.
"""

import os
import sys
import time
import json
import threading
from http.server import HTTPServer, BaseHTTPRequestHandler

# Add root directory to sys.path
PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
if PROJECT_DIR not in sys.path:
    sys.path.insert(0, PROJECT_DIR)

from factory_simulator.loader import ConfigLoader
from factory_simulator.world import World
from factory_simulator.simulation import SimulationManager

DATA_DIR = os.path.join(PROJECT_DIR, "factory_simulator", "data")

# Global reference to active world & sim_manager
_active_world = None
_active_sim_manager = None
system_logs = []
log_lock = threading.Lock()

def add_log(event_type, details=None, level="INFO"):
    timestamp = time.strftime("%H:%M:%S")
    log_entry = {
        "id": f"log_{len(system_logs)+1}_{int(time.time()*1000)}",
        "timestamp": timestamp,
        "type": event_type,
        "details": details or {},
        "level": level
    }
    with log_lock:
        system_logs.append(log_entry)
        if len(system_logs) > 200:
            system_logs.pop(0)

# Initial log
add_log("SystemInitialized", {"message": "Honeywell Industrial Twin Command Server Online"}, "INFO")

def attach_world_listeners(world):
    def event_listener(event):
        level = "INFO"
        if "Fire" in event.type or "Emergency" in event.type:
            level = "CRITICAL"
        elif "Sensor" in event.type or "Smoke" in event.type:
            level = "WARNING"
        add_log(event.type, event.data, level)

    for et in ["SensorTriggered", "FireStarted", "SmokeDetected", "EmergencyTriggered"]:
        world.event_bus.subscribe(et, event_listener)

def get_telemetry_payload():
    world = _active_world
    if not world:
        return {}

    # Gather rooms data
    rooms_data = []
    for r in world.rooms:
        rooms_data.append({
            "id": r.id,
            "name": r.name,
            "type": r.type,
            "rect": [int(r.rect[0]), int(r.rect[1]), int(r.rect[2]), int(r.rect[3])], # [x, y, w, h]
            "capacity": r.capacity,
            "temperature": round(getattr(r, 'temperature', 22.0), 1),
            "smoke_density": round(getattr(r, 'smoke_density', 0.0), 2),
            "fire_level": round(getattr(r, 'fire_level', 0.0), 2),
            "active_fire": getattr(r, 'fire_level', 0.0) > 0.05 or any(f.contains_point(r.rect[0]+r.rect[2]/2, r.rect[1]+r.rect[3]/2) for f in world.fire_sources)
        })

    # Gather fire sensors data
    sensors_data = []
    for s in world.fire_sensors:
        sensors_data.append({
            "id": s.id,
            "type": "Fire Sensor",
            "pos": list(s.pos),
            "room_id": s.room_id,
            "esp32_node_id": s.esp32_node_id,
            "triggered": s.triggered,
            "battery": round(getattr(s, 'battery', 99.0), 1)
        })

    # Smoke sensors
    for s in world.smoke_sensors:
        sensors_data.append({
            "id": s.id,
            "type": "Smoke Sensor",
            "pos": list(s.pos),
            "room_id": s.room_id,
            "esp32_node_id": s.esp32_node_id,
            "triggered": s.triggered,
            "smoke_density": round(getattr(s, 'smoke_value', getattr(s, 'smoke_density', 0.0)), 2),
            "battery": round(getattr(s, 'battery', 99.0), 1)
        })

    # Temp sensors
    for s in world.temp_sensors:
        sensors_data.append({
            "id": s.id,
            "type": "Temperature Sensor",
            "pos": list(s.pos),
            "room_id": s.room_id,
            "esp32_node_id": s.esp32_node_id,
            "triggered": s.triggered,
            "temperature": round(getattr(s, 'temperature', 22.0), 1),
            "battery": round(getattr(s, 'battery', 99.0), 1)
        })

    # ESP32 nodes
    esp32_nodes_data = []
    for node in world.esp32_nodes:
        esp32_nodes_data.append({
            "id": node.id,
            "name": node.name,
            "pos": list(node.pos),
            "ip": node.ip,
            "status": "ONLINE" if getattr(node, 'status', 'ONLINE') == 'ONLINE' else "OFFLINE",
            "temperature": 24.5,
            "smoke_density": 0.02,
            "flame_detected": False
        })

    # Fires data
    fires_data = []
    for f in world.fire_sources:
        fires_data.append({
            "id": f.id,
            "pos": [round(f.x, 1), round(f.y, 1)],
            "radius": round(f.radius, 1),
            "intensity": round(f.intensity, 1)
        })

    # LED Strips data
    led_strips_data = []
    for strip in world.led_strips:
        segment_states = [seg.state.name for seg in strip.segments]
        flow_dir = getattr(strip, 'flow_direction', 1)
        led_strips_data.append({
            "id": strip.id,
            "corridor": getattr(strip, 'corridor', getattr(strip, 'corridor_name', 'Corridor')),
            "start_pos": list(strip.start_pos),
            "end_pos": list(strip.end_pos),
            "mode": strip.mode.name,
            "flow_direction": flow_dir,
            "flow_direction_text": "FORWARD -> EXIT" if flow_dir > 0 else "REVERSED <- ALTERNATE EXIT",
            "segment_states": segment_states
        })

    # Exits data
    exits_data = []
    for ex in world.exits:
        exits_data.append({
            "id": ex.id,
            "name": ex.name,
            "pos": list(ex.pos),
            "width": ex.width,
            "height": ex.height
        })

    # Calculate overall stats
    total_sensors = len(world.fire_sensors) + len(world.smoke_sensors) + len(world.temp_sensors)
    triggered_sensors = sum(1 for s in (world.fire_sensors + world.smoke_sensors + world.temp_sensors) if s.triggered)
    total_occupants = len(world.people)
    evacuated_occupants = sum(1 for p in world.people if getattr(p, 'state', None) != None and getattr(p, 'state').name == 'EVACUATED')
    max_temp = max([r.temperature for r in world.rooms] + [22.0])
    max_smoke = max([r.smoke_density for r in world.rooms] + [0.0])

    # Convert event_bus history directly into log objects
    all_logs = []
    if hasattr(world, 'event_bus') and world.event_bus:
        for idx, evt in enumerate(world.event_bus.history[-50:]):
            lvl = "INFO"
            if "Fire" in evt.type or "Emergency" in evt.type:
                lvl = "CRITICAL"
            elif "Sensor" in evt.type or "Smoke" in evt.type:
                lvl = "WARNING"
            all_logs.append({
                "id": f"eb_{idx}_{evt.timestamp}",
                "timestamp": evt.timestamp,
                "type": evt.type,
                "details": evt.data,
                "level": lvl
            })

    with log_lock:
        all_logs = system_logs[-30:] + all_logs

    return {
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "emergency_mode": world.emergency_mode,
        "firebase_connected": False,
        "stats": {
            "total_sensors": total_sensors,
            "triggered_sensors": triggered_sensors,
            "sensor_health": round(((total_sensors - triggered_sensors) / max(1, total_sensors)) * 100, 1),
            "active_fires": len(world.fire_sources),
            "total_occupants": total_occupants,
            "evacuated_occupants": evacuated_occupants,
            "max_temperature": round(max_temp, 1),
            "max_smoke_density": round(max_smoke, 2),
            "esp32_online": len(world.esp32_nodes)
        },
        "rooms": rooms_data,
        "sensors": sensors_data,
        "esp32_nodes": esp32_nodes_data,
        "fires": fires_data,
        "led_strips": led_strips_data,
        "exits": exits_data,
        "logs": all_logs[-50:]
    }


class CommandCenterHandler(BaseHTTPRequestHandler):
    def _send_cors_headers(self):
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')

    def do_OPTIONS(self):
        self.send_response(200)
        self._send_cors_headers()
        self.end_headers()

    def do_GET(self):
        if self.path == '/api/telemetry':
            payload = get_telemetry_payload()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self._send_cors_headers()
            self.end_headers()
            self.wfile.write(json.dumps(payload).encode('utf-8'))
        else:
            self.send_response(404)
            self.end_headers()

    def do_POST(self):
        content_length = int(self.headers.get('Content-Length', 0))
        body_bytes = self.rfile.read(content_length) if content_length > 0 else b'{}'
        try:
            body = json.loads(body_bytes.decode('utf-8')) if body_bytes else {}
        except Exception:
            body = {}

        world = _active_world
        if not world:
            self.send_response(500)
            self.end_headers()
            return

        if self.path == '/api/trigger_fire':
            room_id = body.get('room_id')
            pos = body.get('pos')

            if not pos and room_id:
                r = world.get_room_by_id(room_id)
                if r:
                    pos = [r.rect[0] + r.rect[2] / 2, r.rect[1] + r.rect[3] / 2]

            if not pos:
                pos = [800, 500]

            world.spawn_fire(tuple(pos))
            add_log("FireTriggeredManual", {"pos": pos, "room_id": room_id}, "CRITICAL")

            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self._send_cors_headers()
            self.end_headers()
            self.wfile.write(json.dumps({"status": "ok", "message": "Fire spawned", "pos": pos}).encode('utf-8'))

        elif self.path == '/api/trigger_evacuation':
            world.trigger_emergency_evacuation()
            add_log("EmergencyEvacuationManual", {"message": "Facility Evacuation Mode Engaged"}, "CRITICAL")

            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self._send_cors_headers()
            self.end_headers()
            self.wfile.write(json.dumps({"status": "ok", "emergency_mode": world.emergency_mode}).encode('utf-8'))

        elif self.path == '/api/reset':
            fresh_data = ConfigLoader.load_factory(DATA_DIR)
            world.reset(fresh_data)
            if _active_sim_manager:
                _active_sim_manager.reset()
            add_log("SystemReset", {"message": "Facility state fully reset to baseline"}, "INFO")

            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self._send_cors_headers()
            self.end_headers()
            self.wfile.write(json.dumps({"status": "ok", "message": "System reset complete"}).encode('utf-8'))
        else:
            self.send_response(404)
            self.end_headers()

class ReusableHTTPServer(HTTPServer):
    allow_reuse_address = True

def start_api_server_thread(world, sim_manager=None, port=8000):
    global _active_world, _active_sim_manager
    _active_world = world
    _active_sim_manager = sim_manager
    attach_world_listeners(world)

    def serve():
        server_address = ('', port)
        try:
            httpd = ReusableHTTPServer(server_address, CommandCenterHandler)
            print(f"[Command Center API] Telemetry Server active at http://localhost:{port}/api/telemetry")
            httpd.serve_forever()
        except Exception as e:
            print(f"[Command Center API] Server thread error: {e}")

    t = threading.Thread(target=serve, daemon=True)
    t.start()
    return t

if __name__ == '__main__':
    layout_data = ConfigLoader.load_factory(DATA_DIR)
    world_inst = World(layout_data)
    sim_mgr = SimulationManager(world_inst)
    
    _active_world = world_inst
    _active_sim_manager = sim_mgr
    attach_world_listeners(world_inst)

    def standalone_sim_loop():
        last_t = time.time()
        while True:
            now = time.time()
            dt = min(now - last_t, 0.1)
            last_t = now
            sim_mgr.update(dt)
            time.sleep(0.05)

    sim_thread = threading.Thread(target=standalone_sim_loop, daemon=True)
    sim_thread.start()

    server_address = ('', 8000)
    httpd = ReusableHTTPServer(server_address, CommandCenterHandler)
    print(f"=================================================================")
    print(f"[Honeywell Command Center Server] Running at http://localhost:8000")
    print(f"[Telemetry Endpoint] http://localhost:8000/api/telemetry")
    print(f"=================================================================")
    httpd.serve_forever()
