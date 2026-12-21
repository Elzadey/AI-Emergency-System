import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from Backend.app.evacuation_run import generate_evacuation_run


class EvacuationRunTests(unittest.TestCase):
    def test_creates_replay_run_and_keeps_other_floors_stationary(self):
        with tempfile.TemporaryDirectory(prefix="aegis_evac_run_") as folder:
            root = Path(folder)
            data = root / "building"; data.mkdir()
            (data / "walkable.json").write_text(json.dumps({
                "floors": [{"id": "floor-1", "components": [{"area_m2": 240,
                    "polygon": [[[0, 0], [20, 0], [20, 12], [0, 12], [0, 0]]]}]}],
                "exits": [{"id": "EXIT-05", "floor": "floor-1", "door": "d5", "type": "escape_exit",
                    "priority": 1, "position": [18, 5], "outdoor_entry": [20.5, 5], "assembly": "AP-3"}],
                "assembly_points": [{"id": "AP-3", "name": "Common safe point", "center": [24, 5],
                    "exits": ["EXIT-05"], "clear_path": True}],
            }), encoding="utf-8")
            (data / "exits_confirmed.json").write_text(json.dumps({"floors": {"floor-1": {"confirmed": True}}}), encoding="utf-8")
            (data / "building_review.json").write_text(json.dumps({"doors": {"d5": {"type": "escape_exit"}},
                "policy": {"exit_priority": [["escape_exit"]]}}), encoding="utf-8")
            frames = []
            for t in range(4):
                frames.append({"t": t, "h": [{"temp": [], "soot": [], "vis": []} for _ in range(3)]})
            fds = root / "hazard_frames.json"
            fds.write_text(json.dumps({"meta": {"nx": 40, "ny": 24, "origin": [0, 0], "cell_m": 0.5,
                "units": {"soot": "mg/m3"}}, "frames": frames}), encoding="utf-8")
            db = root / "aegis.db"
            cx = sqlite3.connect(db)
            cx.executescript("""
                CREATE TABLE sim_runs(id INTEGER PRIMARY KEY AUTOINCREMENT, started TEXT, ended TEXT, agents INTEGER, engine TEXT, seed INTEGER);
                CREATE TABLE sim_people(run_id INTEGER, idx INTEGER, name TEXT, floor TEXT, room TEXT, room_name TEXT, character TEXT, PRIMARY KEY(run_id,idx));
                CREATE TABLE sim_positions(run_id INTEGER, t REAL, idx INTEGER, x REAL, y REAL, z REAL, yaw REAL, state TEXT);
                CREATE TABLE person(run_id INTEGER, person_id TEXT, character TEXT, profile TEXT, spawn_region TEXT, PRIMARY KEY(run_id,person_id));
                CREATE TABLE person_state(run_id INTEGER, t REAL, person_id TEXT, floor TEXT, x REAL, y REAL, heading REAL, speed REAL, state TEXT, activity TEXT, PRIMARY KEY(run_id,t,person_id));
            """)
            cx.commit(); cx.close()
            floor_people = [{"id": "sim:1:1", "idx": 1, "name": "P001", "floor": "floor-1", "room": "r1",
                             "room_name": "Room 1", "character": "Emma.glb", "x": 2.0, "y": 5.0, "z": 0.0},
                            {"id": "sim:1:2", "idx": 2, "name": "P002", "floor": "floor-1", "room": "r1",
                             "room_name": "Room 1", "character": "Amara.glb", "x": 3.0, "y": 6.0, "z": 0.0}]
            all_people = floor_people + [{"idx": 3, "name": "P003", "floor": "floor-2", "room": "r2",
                "room_name": "Floor 2", "character": "Anna.glb", "x": 9.0, "y": 9.0, "z": 3.5}]
            result = generate_evacuation_run({"floor": "floor-1", "fire": {"room": "room-1-010"},
                "people": floor_people, "all_people": all_people, "hazard": {"t": 0.0}}, db, data, fds, root / "runs")
            self.assertEqual(2, result["plan"]["summary"]["routed"])
            self.assertLess(result["plan"]["summary"]["following_distance_max_m"], 0.001)
            self.assertEqual("AP-3", result["plan"]["assembly"]["id"])
            self.assertTrue((Path(result["run_dir"]) / "evac_input.json").is_file())
            self.assertTrue((Path(result["run_dir"]) / "evac_plan.json").is_file())
            cx = sqlite3.connect(db)
            states = cx.execute("SELECT person_id, floor, x, y, state, activity FROM person_state WHERE run_id=? AND t=(SELECT MAX(t) FROM person_state WHERE run_id=?) ORDER BY person_id",
                                (result["db_run_id"], result["db_run_id"])).fetchall()
            cx.close()
            upstairs = next(row for row in states if row[0].endswith(":3"))
            self.assertEqual(("floor-2", 9.0, 9.0, "not_part_of_run", "not_part_of_run"), upstairs[1:])
            self.assertGreater(result["plan"]["summary"]["arrived"], 0)


if __name__ == "__main__":
    unittest.main()
