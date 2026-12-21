"""Phase 2 unit checks; run with the pinned .venv_jupedsim2 Python."""
from __future__ import annotations

import json
import queue
import shutil
import sqlite3
import sys
import threading
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "Backend"
sys.path.insert(0, str(BACKEND))
from app import main as api  # noqa: E402


class FakeProcess:
    def __init__(self, lines):
        self.stdout = iter(lines)


class LiveSimulationTests(unittest.TestCase):
    def test_route_events_update_the_api_route_state(self):
        hub = api.SimHub()
        hub.run_id = "route-test-run"
        hub._enqueue = lambda _item: None
        route = {"idx": 7, "exit_id": "exit-a", "route_status": "walking", "status": "walking"}
        updated = {**route, "hazard_version": 2}
        lines = [
            json.dumps({"type": "event", "event": "evacuation_started", "routes": [route], "exits": [{"id": "exit-a"}]}, separators=(",", ":")),
            json.dumps({"type": "event", "event": "evacuation_routes_updated", "routes": [updated], "hazard_version": 2, "hazard_status": "fds"}, separators=(",", ":")),
            json.dumps({"type": "frame", "t": 1.0, "p": [], "routes": [updated]}, separators=(",", ":")),
            json.dumps({"type": "event", "event": "evacuation_routes_updated", "routes": [{**updated, "status": "arrived"}], "hazard_version": 2, "hazard_status": "fds"}, separators=(",", ":")),
            json.dumps({"type": "frame", "t": 2.0, "p": [], "routes": []}, separators=(",", ":")),
        ]
        hub._read(FakeProcess(lines))
        old_hub = api.hub
        try:
            api.hub = hub
            state = api.sim_routes()
            self.assertFalse(state["active"])
            self.assertEqual("route-test-run", state["run_id"])
            self.assertEqual([], state["routes"])
            self.assertEqual([{"id": "exit-a"}], state["exits"])
            self.assertEqual(2, state["hazard_version"])
            hub.stop()
            self.assertEqual({"active": False, "routes": []}, api.sim_routes())
        finally:
            api.hub = old_hub

    def test_simhub_batches_person_state_and_preserves_legacy_position_writes(self):
        with tempfile.TemporaryDirectory(prefix="aegis_phase2_db_") as folder:
            temp_db = Path(folder) / "aegis.db"
            shutil.copy2(api.DB_PATH, temp_db)
            old_db_path = api.DB_PATH
            try:
                api.DB_PATH = temp_db
                hub = api.SimHub()
                hub.persist_hz = 5.0
                hub.write_queue = queue.Queue(maxsize=1024)
                hub.run_ready = threading.Event()
                hub.writer_thread = threading.Thread(target=hub._write)
                hub.writer_thread.start()
                people = [{"idx": 1, "name": "P001", "floor": "floor-1", "z": 0.0,
                           "room": "room-1-test", "room_name": "Test room", "x": 1.0, "y": 2.0}]
                lines = [json.dumps({"type": "hello", "engine": "jupedsim 2.0.0", "mode": "daily",
                                     "seed": 4, "people": people, "topology": {"assumed_links_excluded": 16}}, separators=(",", ":"))]
                for tick in range(1, 6):
                    lines.append(json.dumps({"type": "frame", "t": tick / 10,
                                             "p": [[1, 1.0 + tick / 10, 2.0, 0.5, 0, "walk", "walking", 1.2]]}, separators=(",", ":")))
                hub._read(FakeProcess(lines))
                hub.writer_thread.join(timeout=5)
                self.assertIsNotNone(hub.run_id, hub.error)
                self.assertEqual(2, hub.person_state_rows)
                self.assertEqual(1, hub.rows)
                self.assertLessEqual(hub.queue_max, 1024)
                self.assertEqual(0, hub.dropped_writes)
                self.assertIsNone(hub.error)

                connection = sqlite3.connect(temp_db)
                person = connection.execute(
                    "SELECT person_id, spawn_region FROM person WHERE run_id=?", (hub.run_id,)
                ).fetchone()
                states = connection.execute(
                    "SELECT t, floor, x, y, heading, speed, state, activity FROM person_state WHERE run_id=? ORDER BY t",
                    (hub.run_id,),
                ).fetchall()
                positions = connection.execute(
                    "SELECT t, idx, x, y, z, yaw, state FROM sim_positions WHERE run_id=?",
                    (hub.run_id,),
                ).fetchall()
                connection.close()
                self.assertEqual((f"sim:{hub.run_id}:1", "room-1-test"), person)
                self.assertEqual(2, len(states))
                self.assertEqual((0.2, "floor-1", 1.2, 2.0, 0.5, 1.2, "walking", "walk"), states[0])
                self.assertEqual((0.4, "floor-1", 1.4, 2.0, 0.5, 1.2, "walking", "walk"), states[1])
                self.assertEqual([(0.5, 1, 1.5, 2.0, 0.0, 0.5, "walking")], positions)
                self.assertEqual("P001", api.sim_people(hub.run_id)["people"][0]["name"])
                self.assertEqual(1, len(api.sim_positions(hub.run_id, limit=1)["rows"]))
                check_db = sqlite3.connect(temp_db)
                self.assertEqual("wal", check_db.execute("PRAGMA journal_mode").fetchone()[0])
                check_db.close()
            finally:
                api.DB_PATH = old_db_path


if __name__ == "__main__":
    unittest.main()
