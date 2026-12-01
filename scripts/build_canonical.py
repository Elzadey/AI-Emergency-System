"""Generate AEGIS building.json and building_graph.json from a PlanTo3D plan."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from aegis_core.building.canonical import build_canonical_building


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("plan", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--building-id", default="AEGIS_BUILDING_001")
    args = parser.parse_args()

    plan = json.loads(args.plan.read_text(encoding="utf-8"))
    building = build_canonical_building(plan, args.building_id)
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "building.json").write_text(json.dumps(building, indent=2) + "\n", encoding="utf-8")
    (args.output / "building_graph.json").write_text(json.dumps(building["navigation_graph"], indent=2) + "\n", encoding="utf-8")
    print(f"wrote {args.output / 'building.json'}")
    print(f"nodes={len(building['navigation_graph']['nodes'])} edges={len(building['navigation_graph']['edges'])}")


if __name__ == "__main__":
    main()
