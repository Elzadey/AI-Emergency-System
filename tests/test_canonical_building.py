import json
from pathlib import Path

from aegis_core.building.canonical import build_canonical_building


PLAN = Path("External_Engines/Building_3D_Generation_Engine/examples/sample_plan.pdf")
DETECTED = Path("building/sample_plan.json")


def test_sample_plan_is_converted_without_fabricated_stairs():
    plan = json.loads(DETECTED.read_text(encoding="utf-8"))
    building = build_canonical_building(plan)

    assert building["coordinate_system"] == "AEGIS_LOCAL_XY"
    assert building["units"] == "meters"
    assert len(building["floors"]) == 1
    assert len(building["rooms"]) == 5
    assert len(building["doors"]) == 4
    assert building["stairs"] == []
    assert "stairs" in building["missing_elements"]
    assert PLAN.exists()


def test_graph_contains_only_detected_opening_connections():
    plan = json.loads(DETECTED.read_text(encoding="utf-8"))
    graph = build_canonical_building(plan)["navigation_graph"]

    assert len(graph["nodes"]) >= 5
    assert graph["edges"]
    assert all(edge["hazard_status"] == "clear" for edge in graph["edges"])
    assert all(edge["source"] != edge["target"] for edge in graph["edges"])
