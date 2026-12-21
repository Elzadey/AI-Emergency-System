"""Checks for the Room 1.010 FDS adapter using the checked-in IFC-derived building data."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))
from app import fds_room  # noqa: E402


class FDSRoomGeometryTests(unittest.TestCase):
    def test_geometry_audit_uses_room_1010_and_adjacent_1013(self) -> None:
        audit = fds_room.geometry_audit()
        self.assertTrue(audit["ok"])
        self.assertEqual([r["id"] for r in audit["rooms"]], ["room-1-010", "room-1-013"])
        self.assertAlmostEqual(audit["rooms"][0]["width_m"], 7.972, places=3)
        self.assertAlmostEqual(audit["rooms"][0]["depth_m"], 7.971, places=3)
        elevations = next(c for c in audit["checks"] if c["check"] == "floor_ceiling_elevations")
        self.assertAlmostEqual(elevations["floor_top_z_m"], 0.15, places=2)
        self.assertAlmostEqual(elevations["ceiling_bottom_z_m"], 3.0, places=2)
        shared = next(c for c in audit["checks"] if c["check"] == "shared_door_and_host")
        self.assertEqual(shared["ifc_door_id"], "2nm530nnHCO8dn$cnuJF6i")
        self.assertEqual(shared["state_source"], "operator-selected; IFC provides geometry only")

    def test_case_uses_actual_ifc_solids_and_explicit_door_state(self) -> None:
        audit = fds_room.geometry_audit()
        states = {door_id: "open" for door_id in audit["door_ids"]}
        states["2nm530nnHCO8dn$cnuJF6i"] = "closed"
        with tempfile.TemporaryDirectory() as tmp:
            original_runs = fds_room.RUNS
            fds_room.RUNS = Path(tmp)
            try:
                run_id, manifest = fds_room.prepare_case(states, 3)
                case = (Path(tmp) / run_id / "aegis_room1010.fds").read_text(encoding="ascii")
            finally:
                fds_room.RUNS = original_runs
        self.assertGreater(manifest["geometry_triangle_count"], 1000)
        self.assertEqual(manifest["door_states"]["2nm530nnHCO8dn$cnuJF6i"], "closed")
        self.assertEqual(manifest["burning_room"], "room-1-010")
        self.assertEqual(manifest["adjacent_non_burning_room"], "room-1-013")
        self.assertEqual(manifest["mesh_plan"]["mesh_count"], 5)
        self.assertIn("&REAC ID='PROPANE', SOOT_YIELD=0.01 /", case)
        self.assertIn("SPEC_ID='SOOT'", case)
        self.assertEqual(case.count("&MESH "), 5)
        shared = next(x for x in manifest["geometry_elements"] if x["id"] == "2nm530nnHCO8dn$cnuJF6i")
        self.assertEqual(shared["closed_leaf"]["source"], "IFC IfcDoor mesh component")
        self.assertGreater(shared["faces"], 0)
        self.assertTrue(any(x["ifc_type"] == "IfcWindow" for x in manifest["geometry_elements"]))

    def test_every_configured_door_requires_operator_state(self) -> None:
        audit = fds_room.geometry_audit()
        with self.assertRaisesRegex(ValueError, "Select open/closed state for every IFC door"):
            fds_room.prepare_case({}, 3)
        with self.assertRaisesRegex(ValueError, "must be exactly"):
            fds_room.prepare_case({door_id: "unknown" for door_id in audit["door_ids"]}, 3)

    def test_export_validation_open_closed_door_and_temp_runs(self) -> None:
        audit = fds_room.geometry_audit()
        door_id = "2nm530nnHCO8dn$cnuJF6i"
        results = {}
        old_runs = fds_room.RUNS
        with tempfile.TemporaryDirectory() as tmp:
            fds_room.RUNS = Path(tmp)
            try:
                for state in ("open", "closed"):
                    states = {d: "open" for d in audit["door_ids"]}; states[door_id] = state
                    rid, manifest = fds_room.prepare_case(states, 1)
                    case = Path(tmp) / rid / "aegis_room1010.fds"
                    results[state] = (case.read_text(encoding="ascii"), manifest["geometry_validation"])
                    self.assertEqual(manifest["geometry_validation"]["record_counts"]["GEOM"], manifest["geometry_element_count"])
                self.assertNotEqual(results["open"][0], results["closed"][0])
                self.assertNotIn("IFC_2nm530nnHCO8dn_cnuJF6i", results["open"][0])
                self.assertIn("IFC_2nm530nnHCO8dn_cnuJF6i", results["closed"][0])
                self.assertEqual(list(Path(tmp).iterdir()).__len__(), 2)
            finally:
                fds_room.RUNS = old_runs

    def test_triangle_validator_detects_invalid_primitives(self) -> None:
        text = "&GEOM ID='IFC_wall1', SURF_ID='IFC_INERT', VERTS=0,0,0, 1,0,0, 0,1,0, 0,0,0, FACES=1,2,3,1, 1,2,4,1 /"
        parsed = fds_room._parse_case_geometry(text)
        self.assertEqual(len(parsed["geoms"]), 1)
        self.assertEqual(parsed["geoms"][0]["vertices"].shape, (4, 3))
        self.assertEqual(parsed["geoms"][0]["faces"].shape, (2, 3))


if __name__ == "__main__":
    unittest.main()
