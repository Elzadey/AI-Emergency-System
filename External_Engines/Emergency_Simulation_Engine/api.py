"""
=================================================================================
Honeywell Industrial Digital Twin - Real-Time Python Telemetry API Server (api.py)
=================================================================================
Exposes all simulation telemetry, room metrics, sensor data, fire incidents,
addressable LED corridor guidance routes, and terminal logs to the React frontend.
Features direct file-bridge IPC sync for Pygame engine & React Command Center.
"""

import os
import sys
import time
import json
import threading
from http.server import HTTPServer, BaseHTTPRequestHandler

# Add project root directory to sys.path
PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
if PROJECT_DIR not in sys.path:
    sys.path.insert(0, PROJECT_DIR)

from factory_simulator.loader import ConfigLoader
from factory_simulator.world import World
from factory_simulator.simulation import SimulationManager

DATA_DIR = os.path.join(PROJECT_DIR, "factory_simulator", "data")
LIVE_TELEMETRY_PATH = os.path.join(DATA_DIR, "live_telemetry.json")
COMMANDS_PATH = os.path.join(DATA_DIR, "commands.json")

# Global reference to active world & sim_manager
_active_world = None
_active_sim_manager = None
_last_sync_time = 0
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
add_log("SystemInitialized", {"message": "Honeywell Industrial Telemetry API Online"}, "INFO")

def attach_world_listeners(world):
    if not hasattr(world, 'event_bus') or not world.event_bus:
        return

    def event_listener(event):
        level = "INFO"
        if "Fire" in event.type or "Emergency" in event.type:
            level = "CRITICAL"
        elif "Sensor" in event.type or "Smoke" in event.type:
            level = "WARNING"
        add_log(event.type, event.data, level)

    for et in ["SensorTriggered", "FireStarted", "SmokeDetected", "EmergencyTriggered"]:
        world.event_bus.subscribe(et, event_listener)

def build_world_telemetry_dict(world):
    """Serializes a World object into a clean dictionary for JSON payload or file bridge."""
    if not world:
        return {}

    # 1. Rooms Telemetry
    rooms_data = []
    for r in world.rooms:
        rooms_data.append({
            "id": r.id,
            "name": r.name,
            "type": r.type,
            "rect": [int(r.rect[0]), int(r.rect[1]), int(r.rect[2]), int(r.rect[3])], # [x, y, width, height]
            "capacity": r.capacity,
            "temperature": round(getattr(r, 'temperature', 22.0), 1),
            "smoke_density": round(getattr(r, 'smoke_density', 0.0), 2),
            "fire_level": round(getattr(r, 'fire_level', 0.0), 2),
            "active_fire": getattr(r, 'fire_level', 0.0) > 0.05 or any(
                f.contains_point(r.rect[0] + r.rect[2] / 2, r.rect[1] + r.rect[3] / 2)
                for f in world.fire_sources
            )
        })

    # 2. Fire Sensors
    fire_sensors_data = []
    for s in world.fire_sensors:
        fire_sensors_data.append({
            "id": s.id,
            "type": "Optical Flame Sensor",
            "pos": list(s.pos),
            "room_id": s.room_id,
            "esp32_node_id": s.esp32_node_id,
            "triggered": s.triggered,
            "battery": round(getattr(s, 'battery', 99.0), 1)
        })

    # 3. Smoke Sensors
    smoke_sensors_data = []
    for s in world.smoke_sensors:
        smoke_sensors_data.append({
            "id": s.id,
            "type": "Photoelectric Smoke Detector",
            "pos": list(s.pos),
            "room_id": s.room_id,
            "esp32_node_id": s.esp32_node_id,
            "triggered": s.triggered,
            "smoke_density": round(getattr(s, 'smoke_value', getattr(s, 'smoke_density', 0.0)), 2),
            "battery": round(getattr(s, 'battery', 99.0), 1)
        })

    # 4. Temperature Sensors
    temp_sensors_data = []
    for s in world.temp_sensors:
        temp_sensors_data.append({
            "id": s.id,
            "type": "RTD Thermal Sensor",
            "pos": list(s.pos),
            "room_id": s.room_id,
            "esp32_node_id": s.esp32_node_id,
            "triggered": s.triggered,
            "temperature": round(getattr(s, 'temperature', 22.0), 1),
            "battery": round(getattr(s, 'battery', 99.0), 1)
        })

    # 5. Combined Sensors List
    all_sensors = []
    for s in world.fire_sensors:
        all_sensors.append({
            "id": s.id,
            "type": "Fire Sensor",
            "pos": list(s.pos),
            "room_id": s.room_id,
            "esp32_node_id": s.esp32_node_id,
            "triggered": s.triggered,
            "battery": round(getattr(s, 'battery', 99.0), 1)
        })
    for s in world.smoke_sensors:
        all_sensors.append({
            "id": s.id,
            "type": "Smoke Sensor",
            "pos": list(s.pos),
            "room_id": s.room_id,
            "esp32_node_id": s.esp32_node_id,
            "triggered": s.triggered,
            "smoke_density": round(getattr(s, 'smoke_value', getattr(s, 'smoke_density', 0.0)), 2),
            "battery": round(getattr(s, 'battery', 99.0), 1)
        })
    for s in world.temp_sensors:
        all_sensors.append({
            "id": s.id,
            "type": "Temperature Sensor",
            "pos": list(s.pos),
            "room_id": s.room_id,
            "esp32_node_id": s.esp32_node_id,
            "triggered": s.triggered,
            "temperature": round(getattr(s, 'temperature', 22.0), 1),
            "battery": round(getattr(s, 'battery', 99.0), 1)
        })

    # 6. ESP32 Microcontroller Nodes
    esp32_nodes_data = []
    for node in world.esp32_nodes:
        node_room = world.get_room_at(node.pos[0], node.pos[1])
        node_temp = node_room.temperature if node_room else 24.5
        node_smoke = node_room.smoke_density if node_room else 0.0
        is_flame = (node_room and node_room.fire_level > 0.05) or any(
            f.contains_point(node.pos[0], node.pos[1]) for f in world.fire_sources
        )
        esp32_nodes_data.append({
            "id": node.id,
            "name": node.name,
            "pos": list(node.pos),
            "ip": node.ip,
            "status": "ONLINE" if getattr(node, 'status', 'ONLINE') == 'ONLINE' else "OFFLINE",
            "temperature": round(node_temp, 1),
            "smoke_density": round(node_smoke, 2),
            "flame_detected": is_flame
        })

    # 7. Active Fire Incidents
    fires_data = []
    for f in world.fire_sources:
        fires_data.append({
            "id": f.id,
            "pos": [round(f.x, 1), round(f.y, 1)],
            "radius": round(f.radius, 1),
            "intensity": round(f.intensity, 1),
            "temperature": round(getattr(f, 'temperature', 400.0), 1)
        })

    # 8. Addressable LED Corridor Guidance Paths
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

    # 9. Emergency Exits
    exits_data = []
    for ex in world.exits:
        exits_data.append({
            "id": ex.id,
            "name": ex.name,
            "pos": list(ex.pos),
            "width": ex.width,
            "height": ex.height
        })

    # 10. System KPI Metrics
    total_sensors = len(all_sensors)
    triggered_sensors = sum(1 for s in all_sensors if s["triggered"])
    total_occupants = len(world.people)
    evacuated_count = sum(1 for p in world.people if getattr(p, 'state', None) != None and getattr(p, 'state').name == 'EVACUATED')
    evacuating_count = sum(1 for p in world.people if getattr(p, 'state', None) != None and getattr(p, 'state').name == 'EVACUATING')
    
    max_temp = max(
        [r.temperature for r in world.rooms] +
        [f.temperature for f in world.fire_sources] +
        [getattr(ts, 'temperature', 22.0) for ts in world.temp_sensors] +
        [22.0]
    )
    max_smoke = max(
        [r.smoke_density for r in world.rooms] +
        [getattr(ss, 'smoke_value', 0.0) for ss in world.smoke_sensors] +
        [0.0]
    )


    # 11. Live Terminal Log Feed
    terminal_logs = []
    if hasattr(world, 'event_bus') and world.event_bus:
        for idx, evt in enumerate(world.event_bus.history[-50:]):
            lvl = "INFO"
            if "Fire" in evt.type or "Emergency" in evt.type:
                lvl = "CRITICAL"
            elif "Sensor" in evt.type or "Smoke" in evt.type:
                lvl = "WARNING"
            terminal_logs.append({
                "id": f"eb_{idx}_{evt.timestamp}",
                "timestamp": evt.timestamp,
                "type": evt.type,
                "details": evt.data,
                "level": lvl
            })

    with log_lock:
        terminal_logs = system_logs[-30:] + terminal_logs

    return {
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "emergency_mode": world.emergency_mode,
        "stats": {
            "total_sensors": total_sensors,
            "triggered_sensors": triggered_sensors,
            "sensor_health": round(((total_sensors - triggered_sensors) / max(1, total_sensors)) * 100, 1),
            "active_fires": len(world.fire_sources),
            "max_temperature": round(max_temp, 1),
            "max_smoke_density": round(max_smoke, 2),
            "esp32_online": len(world.esp32_nodes)
        },
        "rooms": rooms_data,
        "fire_sensors": fire_sensors_data,
        "smoke_sensors": smoke_sensors_data,
        "temp_sensors": temp_sensors_data,
        "sensors": all_sensors,
        "esp32_nodes": esp32_nodes_data,
        "fires": fires_data,
        "led_strips": led_strips_data,
        "exits": exits_data,
        "logs": terminal_logs[-50:]
    }

def sync_pygame_with_telemetry(world, reset_callback=None):
    """
    Called every frame inside Pygame loop to sync live Pygame simulation state with file bridge.
    Checks and executes incoming commands from React UI (spawn fire, toggle evac, reset).
    """
    global _last_sync_time, _active_world
    _active_world = world
    now = time.time()

    # 1. Periodically write Pygame live state to live_telemetry.json (every 100ms)
    if now - _last_sync_time >= 0.1:
        _last_sync_time = now
        try:
            payload = build_world_telemetry_dict(world)
            payload["source"] = "PYGAME_LIVE"
            payload["file_time"] = time.time()
            temp_path = LIVE_TELEMETRY_PATH + ".tmp"
            with open(temp_path, 'w', encoding='utf-8') as f:
                json.dump(payload, f)
            os.replace(temp_path, LIVE_TELEMETRY_PATH)
        except Exception:
            pass

    # 2. Check for incoming command file from React API POST requests
    if os.path.exists(COMMANDS_PATH):
        try:
            with open(COMMANDS_PATH, 'r', encoding='utf-8') as f:
                cmd_data = json.load(f)
            os.remove(COMMANDS_PATH)

            action = cmd_data.get("action")
            if action == "spawn_fire":
                pos = cmd_data.get("pos", [800, 500])
                world.spawn_fire(tuple(pos))
            elif action == "trigger_evacuation":
                world.trigger_emergency_evacuation()
            elif action == "reset":
                if reset_callback:
                    reset_callback()
                else:
                    fresh_data = ConfigLoader.load_factory(DATA_DIR)
                    world.reset(fresh_data)
        except Exception:
            pass

def get_full_simulation_payload():
    """Returns live telemetry payload. Prioritizes Pygame live file bridge."""
    if os.path.exists(LIVE_TELEMETRY_PATH):
        try:
            with open(LIVE_TELEMETRY_PATH, 'r', encoding='utf-8') as f:
                data = json.load(f)
                if data and isinstance(data, dict) and "rooms" in data:
                    return data
        except Exception:
            pass

    if _active_world:
        return build_world_telemetry_dict(_active_world)

    return {"error": "Simulation world instance not initialized"}

class PythonTelemetryAPIHandler(BaseHTTPRequestHandler):
    def _send_cors_headers(self):
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')

    def do_OPTIONS(self):
        self.send_response(200)
        self._send_cors_headers()
        self.end_headers()

    def do_GET(self):
        if self.path in ['/api/telemetry', '/api/simulation', '/']:
            payload = get_full_simulation_payload()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self._send_cors_headers()
            self.end_headers()
            self.wfile.write(json.dumps(payload).encode('utf-8'))
        elif self.path == '/api/health':
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self._send_cors_headers()
            self.end_headers()
            self.wfile.write(json.dumps({"status": "healthy", "service": "Honeywell Telemetry API"}).encode('utf-8'))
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

        if self.path == '/api/trigger_fire':
            room_id = body.get('room_id')
            pos = body.get('pos')

            if not pos and room_id and _active_world:
                r = _active_world.get_room_by_id(room_id)
                if r:
                    pos = [r.rect[0] + r.rect[2] / 2, r.rect[1] + r.rect[3] / 2]

            if not pos:
                pos = [800, 500]

            # 1. Update in-memory world if active
            if _active_world:
                _active_world.spawn_fire(tuple(pos))

            # 2. Write to command file for Pygame window thread
            try:
                with open(COMMANDS_PATH, 'w', encoding='utf-8') as f:
                    json.dump({"action": "spawn_fire", "pos": pos, "room_id": room_id}, f)
            except Exception:
                pass

            add_log("FireTriggeredManual", {"pos": pos, "room_id": room_id}, "CRITICAL")

            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self._send_cors_headers()
            self.end_headers()
            self.wfile.write(json.dumps({"status": "ok", "message": "Fire spawned", "pos": pos}).encode('utf-8'))

        elif self.path == '/api/trigger_evacuation':
            if _active_world:
                _active_world.trigger_emergency_evacuation()

            try:
                with open(COMMANDS_PATH, 'w', encoding='utf-8') as f:
                    json.dump({"action": "trigger_evacuation"}, f)
            except Exception:
                pass

            add_log("EmergencyEvacuationManual", {"message": "Facility Evacuation Mode Engaged"}, "CRITICAL")

            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self._send_cors_headers()
            self.end_headers()
            self.wfile.write(json.dumps({"status": "ok", "message": "Evacuation triggered"}).encode('utf-8'))

        elif self.path == '/api/reset':
            if _active_world:
                fresh_data = ConfigLoader.load_factory(DATA_DIR)
                _active_world.reset(fresh_data)
            if _active_sim_manager:
                _active_sim_manager.reset()

            try:
                with open(COMMANDS_PATH, 'w', encoding='utf-8') as f:
                    json.dump({"action": "reset"}, f)
            except Exception:
                pass

            add_log("SystemReset", {"message": "Facility state fully reset to baseline"}, "INFO")

            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self._send_cors_headers()
            self.end_headers()
            self.wfile.write(json.dumps({"status": "ok", "message": "System reset complete"}).encode('utf-8'))
        else:
            self.send_response(404)
            self.end_headers()

def free_port(port=8000):
    """Ensures port is free by terminating any stale server process holding the port."""
    import subprocess
    try:
        if sys.platform.startswith('win'):
            cmd = f'cmd /c "for /f "tokens=5" %a in (\'netstat -aon ^| findstr :{port}\') do taskkill /F /PID %a"'
            subprocess.run(cmd, shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            subprocess.run(f"fuser -k {port}/tcp", shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(0.3)
    except Exception:
        pass

class ReusableHTTPServer(HTTPServer):
    allow_reuse_address = True

def start_api_server(world, sim_manager=None, port=8000):
    """Starts the Python Telemetry API Server on a background daemon thread."""
    global _active_world, _active_sim_manager
    _active_world = world
    _active_sim_manager = sim_manager
    attach_world_listeners(world)

    def serve():
        server_address = ('', port)
        try:
            httpd = ReusableHTTPServer(server_address, PythonTelemetryAPIHandler)
            print(f"[Python API] Telemetry Server active at http://localhost:{port}/api/telemetry")
            httpd.serve_forever()
        except Exception:
            free_port(port)
            try:
                httpd = ReusableHTTPServer(server_address, PythonTelemetryAPIHandler)
                print(f"[Python API] Telemetry Server re-bound at http://localhost:{port}/api/telemetry")
                httpd.serve_forever()
            except Exception as e:
                print(f"[Python API] Server thread notice: {e}")

    t = threading.Thread(target=serve, daemon=True)
    t.start()
    return t

if __name__ == '__main__':
    # When run directly: python api.py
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
            sync_pygame_with_telemetry(world_inst)
            time.sleep(0.05)

    sim_thread = threading.Thread(target=standalone_sim_loop, daemon=True)
    sim_thread.start()

    server_address = ('', 8000)
    httpd = ReusableHTTPServer(server_address, PythonTelemetryAPIHandler)
    print(f"=================================================================")
    print(f"[Honeywell Telemetry API] Python API Server running at http://localhost:8000")
    print(f"[Telemetry Endpoint] http://localhost:8000/api/telemetry")
    print(f"[Simulation Endpoint] http://localhost:8000/api/simulation")
    print(f"=================================================================")
    httpd.serve_forever()
