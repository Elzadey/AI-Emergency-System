"""Small central API for canonical building data.

The API deliberately exposes only completed, authoritative artifacts. Simulation
workers will be added behind the same boundary once their native prerequisites
are available; no endpoint fabricates fire or pedestrian state.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.staticfiles import StaticFiles

from aegis_core.building.canonical import build_canonical_building

ROOT = Path(__file__).resolve().parents[1]
BUILDING_ROOT = ROOT / "building"
PLAN_TO_3D = ROOT / "External_Engines" / "Building_3D_Generation_Engine"

app = FastAPI(title="AEGIS API", version="0.1.0")
if (PLAN_TO_3D / "examples").is_dir():
    app.mount("/building-assets", StaticFiles(directory=PLAN_TO_3D / "examples"), name="building-assets")


def _building_path(building_id: str) -> Path:
    if not building_id or Path(building_id).name != building_id:
        raise HTTPException(status_code=400, detail="invalid building id")
    return BUILDING_ROOT / building_id / "building.json"


def _read_building(building_id: str) -> dict:
    path = _building_path(building_id)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="building not found")
    return json.loads(path.read_text(encoding="utf-8"))


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/building/{building_id}")
def get_building(building_id: str) -> dict:
    return _read_building(building_id)


@app.get("/building/{building_id}/graph")
def get_graph(building_id: str) -> dict:
    return _read_building(building_id)["navigation_graph"]


@app.post("/building/process")
def process_building(file: UploadFile = File(...)) -> dict[str, str | int]:
    if file.content_type not in ("application/pdf", "application/octet-stream") and not (file.filename or "").lower().endswith(".pdf"):
        raise HTTPException(status_code=415, detail="a PDF floor plan is required")
    job_id = f"AEGIS_BUILDING_{uuid.uuid4().hex[:12]}"
    job_dir = BUILDING_ROOT / job_id
    job_dir.mkdir(parents=True, exist_ok=False)
    source = job_dir / "source.pdf"
    with source.open("wb") as destination:
        shutil.copyfileobj(file.file, destination)
    plan_path = job_dir / "plan.json"
    detector = PLAN_TO_3D / "detect.py"
    result = subprocess.run([sys.executable, str(detector), str(source), str(plan_path)], cwd=PLAN_TO_3D, capture_output=True, text=True, timeout=300)
    if result.returncode != 0 or not plan_path.is_file():
        detail = (result.stderr or result.stdout or "PlanTo3D detection failed")[-2000:]
        raise HTTPException(status_code=422, detail=detail)
    building = build_canonical_building(json.loads(plan_path.read_text(encoding="utf-8")), job_id)
    (job_dir / "building.json").write_text(json.dumps(building, indent=2) + "\n", encoding="utf-8")
    (job_dir / "building_graph.json").write_text(json.dumps(building["navigation_graph"], indent=2) + "\n", encoding="utf-8")
    return {"building_id": job_id, "rooms": len(building["rooms"]), "doors": len(building["doors"]), "graph_nodes": len(building["navigation_graph"]["nodes"])}
