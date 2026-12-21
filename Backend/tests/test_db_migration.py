"""Phase 1 migration tests against a temporary copy of the existing database."""
from __future__ import annotations

import hashlib
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path


BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))
from app import db  # noqa: E402


SOURCE_DB = BACKEND_DIR / "data" / "aegis.db"
LEGACY_TABLES = ("sim_runs", "sim_people", "sim_positions")
NEW_TABLES = (
    "schema_version", "person", "person_state", "camera", "frame", "frame_truth", "frame_variant", "detection",
    "region_state", "assessment", "exit_status", "evac_plan", "event",
)


def legacy_snapshot(path: Path) -> dict[str, tuple[str, int, str]]:
    connection = sqlite3.connect(path)
    result = {}
    for table in LEGACY_TABLES:
        create_sql = connection.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (table,)
        ).fetchone()[0]
        digest = hashlib.sha256()
        count = 0
        for row in connection.execute(f"SELECT * FROM {table} ORDER BY rowid"):
            digest.update(repr(tuple(row)).encode("utf-8"))
            digest.update(b"\n")
            count += 1
        result[table] = (create_sql, count, digest.hexdigest())
    connection.close()
    return result


class Phase1MigrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory(prefix="aegis_phase1_")
        self.temp_db = Path(self.temp_dir.name) / "aegis_test.db"
        shutil.copy2(SOURCE_DB, self.temp_db)
        self.before = legacy_snapshot(self.temp_db)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_migration_is_idempotent_preserves_legacy_and_supports_all_tables(self) -> None:
        db.migrate(self.temp_db)
        first_counts = self._table_counts()
        db.migrate(self.temp_db)
        self.assertEqual(first_counts, self._table_counts())
        self.assertEqual(self.before, legacy_snapshot(self.temp_db))

        connection = db.connect(self.temp_db)
        try:
            version = connection.execute(
                "SELECT version, run_id FROM schema_version"
            ).fetchall()
            self.assertEqual([(1, None), (2, None), (3, None)], [tuple(row) for row in version])
            run_id = connection.execute("SELECT id FROM sim_runs ORDER BY id LIMIT 1").fetchone()[0]
            self.assertEqual(self.before["sim_people"][1], connection.execute(
                "SELECT COUNT(*) FROM person"
            ).fetchone()[0])
            # person_state is sampled at 5 Hz in Phase 2b while legacy sim_positions
            # stays at 2 Hz, so existing databases can legitimately contain more
            # state rows than position rows. Migration must retain at least the
            # legacy ground-truth position history.
            self.assertGreaterEqual(connection.execute(
                "SELECT COUNT(*) FROM person_state"
            ).fetchone()[0], self.before["sim_positions"][1])

            for idx in range(30):
                person_id = f"sim:{run_id}:{100000 + idx}"
                connection.execute(
                    "INSERT INTO person(run_id, person_id, character, profile, spawn_region) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (run_id, person_id, "agent.glb", '{"mobility":"standard"}', "room-test"),
                )
                connection.execute(
                    "INSERT INTO person_state(run_id,t,person_id,floor,x,y,heading,speed,state,activity) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (run_id, 999999.0, person_id, "floor-1", 1.0, 2.0, 0.5, 1.2, "walking", "walk"),
                )

            person_id = f"sim:{run_id}:100000"
            connection.execute(
                "INSERT INTO camera VALUES (?,?,?,?,?)",
                (run_id, "cam-test", '{"x":1,"y":2,"z":3}', 90.0, '["room-test"]'),
            )
            connection.execute(
                "INSERT INTO frame VALUES (?,?,?,?,?)",
                (run_id, "cam-test", 999999.0, "day", "frames/test.jpg"),
            )
            connection.execute(
                "INSERT INTO frame_truth(run_id,camera_id,t,lighting,person_id,bbox,activity,distance_m,"
                "occlusion_ratio,visible,in_frustum,visible_ratio,projected_bbox) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (run_id, "cam-test", 999999.0, "day", person_id, "[10,20,80,160]", "walk", 5.2, 0.2, 1,
                 1, 0.8, "[8,18,82,164]"),
            )
            connection.execute(
                "INSERT INTO frame_variant VALUES (?,?,?,?,?,?)",
                (run_id, "cam-test", 999999.0, "day", "cctv-look", "frames/test-look.jpg"),
            )
            connection.execute(
                "INSERT INTO frame VALUES (?,?,?,?,?)",
                (run_id, "cam-test", 999999.1, "night", "frames/test-night.jpg"),
            )
            connection.execute(
                "INSERT INTO frame_variant VALUES (?,?,?,?,?,?)",
                (run_id, "cam-test", 999999.1, "night", "dark-reference", "frames/test-dark-reference.jpg"),
            )
            connection.execute(
                "INSERT INTO detection VALUES (?,?,?,?,?,?,?,?,?)",
                (run_id, 1, "cam-test", 999999.0, "test-model", "person", "[1,2,3,4]", 0.99, person_id),
            )
            connection.execute(
                "INSERT INTO region_state VALUES (?,?,?,?,?,?,?,?,?,?)",
                (run_id, "room-test", 999999.0, 30, 25, 3, 2, 0, 0, 0.95),
            )
            connection.execute(
                "INSERT INTO assessment VALUES (?,?,?,?,?,?)",
                (run_id, 999999.0, "building", "building", "low", '["test"]'),
            )
            connection.execute(
                "INSERT INTO exit_status VALUES (?,?,?,?,?)",
                (run_id, 999999.0, "exit-test", 1, "clear"),
            )
            connection.execute(
                "INSERT INTO evac_plan VALUES (?,?,?,?,?)",
                (run_id, 999999.0, person_id, "exit-test", "[[1,2],[2,2]]"),
            )
            connection.execute(
                "INSERT INTO event VALUES (?,?,?,?,?)",
                (run_id, 1, 999999.0, "test", '{"ok":true}'),
            )
            connection.commit()

            self.assertEqual(30, connection.execute(
                "SELECT COUNT(*) FROM person WHERE run_id=? AND person_id LIKE ?",
                (run_id, f"sim:{run_id}:100%"),
            ).fetchone()[0])
            self.assertEqual(30, connection.execute(
                "SELECT COUNT(*) FROM person_state WHERE run_id=? AND t=?",
                (run_id, 999999.0),
            ).fetchone()[0])
            truth = connection.execute(
                "SELECT bbox,activity,distance_m,occlusion_ratio,visible,in_frustum,visible_ratio,projected_bbox FROM frame_truth "
                "WHERE run_id=? AND camera_id=? AND t=? AND lighting=? AND person_id=?",
                (run_id, "cam-test", 999999.0, "day", person_id),
            ).fetchone()
            self.assertEqual(("[10,20,80,160]", "walk", 5.2, 0.2, 1, 1, 0.8, "[8,18,82,164]"), tuple(truth))
            connection.execute(
                "INSERT INTO region_state VALUES (?,?,?,?,?,?,?,?,?,?)",
                (run_id, "api-region", 999999.0, 30, 25, 3, 2, 0, 0, 0.95),
            )
            connection.commit()
            for table in NEW_TABLES[2:]:
                self.assertGreater(connection.execute(
                    f"SELECT COUNT(*) FROM {table} WHERE run_id=?", (run_id,)
                ).fetchone()[0], 0, table)
            for table in NEW_TABLES:
                columns = {row[1] for row in connection.execute(f"PRAGMA table_info({table})")}
                self.assertIn("run_id", columns, table)
            self.assertGreater(connection.execute("SELECT COUNT(*) FROM person WHERE run_id=?", (run_id,)).fetchone()[0], 30)
            self.assertEqual(self.before, legacy_snapshot(self.temp_db))

            from app import main as api
            original_db_path = api.DB_PATH
            try:
                api.DB_PATH = self.temp_db
                self.assertTrue(api.sim_runs())
                self.assertTrue(api.sim_people(run_id)["people"])
                self.assertEqual(1, len(api.sim_positions(run_id, limit=1)["rows"]))
                people = api.people_at_time(t=999999.0, run_id=run_id)["people"]
                self.assertIn(person_id, {row["person_id"] for row in people})
                track = api.person_track(person_id)["track"]
                self.assertEqual(1, len(track))
                self.assertEqual(run_id, track[0]["run_id"])
                self.assertEqual(999999.0, track[0]["t"])
                regions = api.regions_state(t=999999.0, run_id=run_id)["regions"]
                self.assertIn("api-region", {row["region_id"] for row in regions})
            finally:
                api.DB_PATH = original_db_path
        finally:
            connection.close()

    def _table_counts(self) -> dict[str, int]:
        connection = sqlite3.connect(self.temp_db)
        counts = {table: connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                  for table in NEW_TABLES}
        connection.close()
        return counts


if __name__ == "__main__":
    unittest.main()
