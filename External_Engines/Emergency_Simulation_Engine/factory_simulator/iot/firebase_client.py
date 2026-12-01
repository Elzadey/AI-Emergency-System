"""
Firebase Realtime Database Non-Blocking Client for Physical ESP32 IoT Nodes.
Polls Firebase REST API in a background thread and syncs live sensor data to Pygame World.
"""
import time
import json
import threading
import urllib.request
import urllib.error

class FirebaseIoTClient:
    def __init__(self, database_url=None, world=None, poll_interval=1.0):
        self.database_url = database_url or "https://your-firebase-db.firebaseio.com"
        if self.database_url.endswith("/"):
            self.database_url = self.database_url[:-1]
            
        self.world = world
        self.poll_interval = poll_interval
        self.running = False
        self.thread = None
        self.connected = False
        self.last_update_time = 0
        self.esp32_data = {}
        self.active_fires_triggered = set()

    def set_world(self, world):
        self.world = world

    def set_database_url(self, url):
        if url.endswith("/"):
            url = url[:-1]
        self.database_url = url

    def start(self):
        if self.running:
            return
        self.running = True
        self.thread = threading.Thread(target=self._poll_loop, daemon=True)
        self.thread.start()

    def stop(self):
        self.running = False
        if self.thread and self.thread.is_alive():
            self.thread.join(timeout=1.0)

    def _poll_loop(self):
        endpoint = f"{self.database_url}/esp32_devices.json"
        
        while self.running:
            try:
                req = urllib.request.Request(
                    endpoint,
                    headers={"User-Agent": "Pygame-DigitalTwin-IoT/1.0", "Accept": "application/json"}
                )
                with urllib.request.urlopen(req, timeout=3.0) as response:
                    if response.status == 200:
                        raw_data = response.read().decode('utf-8')
                        data = json.loads(raw_data)
                        if data and isinstance(data, dict):
                            self.esp32_data = data
                            self.connected = True
                            self.last_update_time = time.time()
                            self._process_telemetry(data)
            except Exception as e:
                self.connected = False
            
            time.sleep(self.poll_interval)

    def _process_telemetry(self, devices_data):
        if not self.world:
            return

        for dev_id, dev_info in devices_data.items():
            if not isinstance(dev_info, dict):
                continue

            temp = dev_info.get("temperature", 25.0)
            smoke = dev_info.get("smoke_density", 0.0)
            flame = dev_info.get("flame_detected", False)
            room_id = dev_info.get("room_id", "room_mfg_a")
            pos = dev_info.get("pos", [800, 500])

            # Update matching room in Pygame simulation
            room = self.world.get_room_by_id(room_id)
            if room:
                room.temperature = max(room.temperature, temp)
                room.smoke_density = max(room.smoke_density, smoke)

            # Trigger Fire Simulation if Flame / High Temp / High Smoke detected
            if (flame or temp > 55.0 or smoke > 0.45) and dev_id not in self.active_fires_triggered:
                self.active_fires_triggered.add(dev_id)
                self.world.spawn_fire(tuple(pos))
