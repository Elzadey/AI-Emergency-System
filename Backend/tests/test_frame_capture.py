"""Phase 4 replay state, camera-selection, and class-balance helpers."""
from __future__ import annotations

import math
import sqlite3
import sys
import unittest
from pathlib import Path


BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))
from app.frame_capture import frame_class_balance, person_in_camera, person_states_at, select_camera_subset  # noqa: E402


class ReplayStateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.connection = sqlite3.connect(":memory:")
        self.connection.execute("CREATE TABLE sim_runs(id INTEGER PRIMARY KEY)")
        self.connection.execute("CREATE TABLE person(run_id INTEGER, person_id TEXT, PRIMARY KEY(run_id,person_id))")
        self.connection.execute("""CREATE TABLE person_state(
            run_id INTEGER,t REAL,person_id TEXT,floor TEXT,x REAL,y REAL,heading REAL,
            speed REAL,state TEXT,activity TEXT,PRIMARY KEY(run_id,t,person_id))""")
        self.connection.execute("INSERT INTO sim_runs VALUES (9)")
        self.connection.execute("INSERT INTO person VALUES (9,'sim:9:0')")
        self.connection.executemany(
            "INSERT INTO person_state VALUES (?,?,?,?,?,?,?,?,?,?)",
            [(9, 0.2, "sim:9:0", "floor-1", 0.0, 1.0, 3.05, 1.0, "walking", "walk"),
             (9, 0.4, "sim:9:0", "floor-1", 2.0, 3.0, -3.05, 2.0, "standing", "dwell")],
        )

    def tearDown(self) -> None:
        self.connection.close()

    def test_interpolates_only_between_stored_rows_and_wraps_heading(self) -> None:
        state = person_states_at(self.connection, 9, 0.3, {"floor-1": 0.0})[0]
        self.assertAlmostEqual(1.0, state["x"])
        self.assertAlmostEqual(2.0, state["y"])
        self.assertAlmostEqual(math.pi, abs(state["heading"]), places=2)
        self.assertEqual("walk", state["activity"])
        self.assertEqual(0.0, state["z"])

    def test_exact_timestamp_is_exact_and_out_of_range_is_rejected(self) -> None:
        exact = person_states_at(self.connection, 9, 0.4)[0]
        self.assertEqual(2.0, exact["x"])
        self.assertEqual(-3.05, exact["heading"])
        with self.assertRaisesRegex(ValueError, "no stored state bracket"):
            person_states_at(self.connection, 9, 0.5)

    def test_camera_projection_and_subset_use_floor_one_records(self) -> None:
        camera = {"id": "room-test", "kind": "room", "floor": "floor-1",
                  "pos": [0.0, 0.0, 2.0], "target": [0.0, 10.0, 1.0], "fov": 80.0}
        person = {"floor": "floor-1", "x": 0.0, "y": 5.0, "z": 0.0}
        self.assertTrue(person_in_camera(person, camera))
        cameras = [camera, {**camera, "id": "room-2", "kind": "room"},
                   {**camera, "id": "room-3", "kind": "room"},
                   {**camera, "id": "corr-1", "kind": "corridor"},
                   {**camera, "id": "corr-2", "kind": "corridor"},
                   {**camera, "id": "out-1", "kind": "outdoor", "floor": "outdoor"}]
        selected = select_camera_subset(cameras, {0.3: [person]}, limit=5)
        self.assertEqual({"room-test", "room-2", "room-3", "corr-1", "corr-2"}, {c["id"] for c in selected})
        self.assertTrue(all(c["floor"] == "floor-1" for c in selected))

    def test_class_balance_counts_zero_one_and_multiple(self) -> None:
        self.assertEqual({"0": 1, "1": 2, "2+": 2}, frame_class_balance([0, 1, 1, 2, 6]))


if __name__ == "__main__":
    unittest.main()
