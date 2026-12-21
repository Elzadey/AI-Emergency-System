"""AEGIS Phase 1 backend: serves the IFC-derived building data (read-only)."""
import asyncio, json, os, queue, sqlite3, subprocess, sys, threading, time
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field
from typing import Literal, Optional
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
try:
    from . import db as db_module
    from . import fds_room as fds_room_module
except ImportError:
    try:
        from app import db as db_module
        from app import fds_room as fds_room_module
    except ImportError:
        import db as db_module
        import fds_room as fds_room_module

DATA = Path(__file__).resolve().parents[1] / "data" / "building"
DATA_ROOT = Path(__file__).resolve().parents[1] / "data"
FRAMES_ROOT = DATA_ROOT / "frames"
DIST = Path(__file__).resolve().parents[2] / "Frontend" / "dist"
IFC_SOURCE = Path(__file__).resolve().parents[2] / "Building" / "Agricultural Research Center.ifc"
app = FastAPI(title="AEGIS Building API", version="1.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET", "PUT", "POST"], allow_headers=["*"])


class FDSRunRequest(BaseModel):
    room_id: Literal["room-1-010"] = "room-1-010"
    door_states: dict[str, Literal["open", "closed"]]
    duration_s: float = 60.0


@lru_cache(maxsize=None)
def load(name: str):
    p = DATA / name
    if not p.exists():
        raise HTTPException(503, f"{name} missing. Run Backend/tools/extract_building.py then derive_rooms.py")
    return json.loads(p.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def element_index():
    return {e["id"]: e for e in load("building_metadata.json")["elements"]}


@app.get("/api/health")
def health():
    return {"ok": True, "files": {n: (DATA / n).exists() for n in
            ("building.glb", "building_metadata.json", "plans.json", "rooms.json", "navigation.json", "furniture.glb",
                                                       "round.json", "cameras.json", "colors.json")}}


@app.get("/api/building")
def building():
    m = load("building_metadata.json")
    return {"name": "Agricultural Research Center", "source": m["source"], "units": m["units"],
            "coordinate_system": m["coordinate_system"], "floors": m["floors"], "counts": m["counts"],
            "room_count": len(load("rooms.json"))}


@app.get("/api/elements")
def elements():
    return load("building_metadata.json")["elements"]


@app.get("/api/elements/{guid}")
def element(guid: str):
    e = element_index().get(guid)
    if not e:
        raise HTTPException(404, "element not found")
    return e


@app.get("/api/plans/{floor_id}")
def plan(floor_id: str):
    p = load("plans.json")["floors"].get(floor_id)
    if p is None:
        raise HTTPException(404, "floor not found")
    return {"floor": floor_id, **p}


@app.get("/api/jupedsim/building.ifc")
def jupedsim_building_ifc():
    """Serve the original IFC for JuPedSim Web's supported building import."""
    if not IFC_SOURCE.is_file():
        raise HTTPException(404, "source IFC building file not found")
    return FileResponse(IFC_SOURCE, media_type="application/octet-stream",
                        filename="Agricultural Research Center.ifc")


@app.get("/api/rooms")
def rooms(floor: str | None = None):
    r = load("rooms.json")
    return [x for x in r if x["floor"] == floor] if floor else r


@app.get("/api/rooms/{room_id}")
def room(room_id: str):
    for r in load("rooms.json"):
        if r["id"] == room_id:
            return r
    raise HTTPException(404, "room not found")


# ---------------------------------------------------------------- FDS hazard frames (smoke / temperature / visibility)
FDS_RUNS = DATA_ROOT / "fds_runs"


def _all_hazard_files():
    return [c for c in list(FDS_RUNS.glob("*/hazard_frames.json")) + list(FDS_RUNS.glob("*/*/hazard_frames.json")) if c.is_file()]


def _hazard_file(run_id: Optional[str], room: Optional[str] = None) -> Path:
    """hazard_frames.json of a run; room=<room id> picks the newest run whose fire is in that room; default = newest run."""
    if run_id and run_id != "latest":
        if "/" in run_id or "\\" in run_id or ".." in run_id:
            raise HTTPException(400, "bad run_id")
        base = FDS_RUNS / run_id
        cands = [c for c in list(base.glob("hazard_frames.json")) + list(base.glob("*/hazard_frames.json")) if c.is_file()]
    else:
        cands = _all_hazard_files()
    if room:
        cands = [c for c in cands if _hazard_json(str(c), c.stat().st_mtime)["meta"].get("fire_room", "room-1-010") == room]
    if not cands:
        raise HTTPException(404, "No FDS hazard_frames.json found" + (f" for {room}" if room else "") + ". Run fds_to_json.py inside a finished FDS run folder.")
    return max(cands, key=lambda c: c.stat().st_mtime)


@lru_cache(maxsize=8)
def _hazard_json(path: str, mtime: float):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _hazard(run_id: Optional[str], room: Optional[str] = None):
    f = _hazard_file(run_id, room)
    data = _hazard_json(str(f), f.stat().st_mtime)
    rid = f.parent.relative_to(FDS_RUNS).as_posix()
    return rid, f, data


@app.get("/api/fire/rooms")
def fire_rooms():
    """Rooms that have a finished FDS fire simulation (newest run per room)."""
    best = {}
    for c in _all_hazard_files():
        m = _hazard_json(str(c), c.stat().st_mtime)["meta"]
        rid = m.get("fire_room", "room-1-010")
        if rid not in best or c.stat().st_mtime > best[rid][0]:
            best[rid] = (c.stat().st_mtime, {"room_id": rid, "name": m.get("fire_name", "Room 1.010"), "fire_xy": m.get("fire_xy"),
                                             "run_id": c.parent.relative_to(FDS_RUNS).as_posix(), "duration_s": m.get("frame_dt_s", 1.0)})
    return sorted((v[1] for v in best.values()), key=lambda r: r["room_id"])


@app.get("/api/fire/meta")
def fire_meta(run_id: Optional[str] = None, room: Optional[str] = None):
    rid, f, data = _hazard(run_id, room)
    return {**data["meta"], "run_id": rid, "frame_count": len(data["frames"]), "duration_s": data["frames"][-1]["t"]}


@app.get("/api/fire/frames")
def fire_frame(t: float = 0.0, run_id: Optional[str] = None, room: Optional[str] = None):
    """One frame (nearest at or before t seconds). Sparse: cell index = row*nx + col, cells at ambient omitted."""
    rid, f, data = _hazard(run_id, room)
    frames = data["frames"]
    pick = frames[0]
    for fr in frames:
        if fr["t"] <= t:
            pick = fr
    return {"run_id": rid, "meta": data["meta"], "frame": pick}


@app.get("/api/fire/all")
def fire_all(run_id: Optional[str] = None, room: Optional[str] = None):
    """The whole hazard_frames.json (the browser replays it locally at 1 s = 1 s)."""
    return FileResponse(_hazard_file(run_id, room), media_type="application/json")


# ---------------------------------------------------------------- Room-scoped FDS simulation (IFC geometry; no database schema change)
@app.get("/api/fds/room/{room_id}")
def fds_room_config(room_id: str):
    if room_id != "room-1-010":
        raise HTTPException(404, "FDS room model is currently configured for Room 1.010 only")
    try:
        return fds_room_module.geometry_audit()
    except Exception as exc:
        raise HTTPException(409, f"IFC geometry validation failed: {exc}") from exc


@app.get("/api/fds/runs")
def fds_runs():
    return fds_room_module.list_runs()


@app.post("/api/fds/run")
def fds_start_run(body: FDSRunRequest, request: Request):
    _require_local_desktop(request)
    try:
        run_id, manifest = fds_room_module.prepare_case(body.door_states, body.duration_s)
        return fds_room_module.start(run_id)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(503, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(500, f"Could not start FDS: {exc}") from exc


@app.get("/api/fds/run/{run_id}")
def fds_run_status(run_id: str):
    try:
        return fds_room_module.run_status(run_id)
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc


@app.get("/api/fds/run/{run_id}/files/{name}")
def fds_run_file(run_id: str, name: str):
    try:
        path = fds_room_module.run_file(run_id, name)
        return FileResponse(path, filename=path.name)
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc


@app.post("/api/fds/run/{run_id}/stop")
def fds_stop_run(run_id: str, request: Request):
    _require_local_desktop(request)
    try:
        return fds_room_module.stop(run_id)
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc


@app.post("/api/fds/run/{run_id}/smokeview")
def fds_smokeview(run_id: str, request: Request):
    _require_local_desktop(request)
    try:
        return fds_room_module.launch_smokeview(run_id)
    except FileNotFoundError as exc:
        raise HTTPException(409, str(exc)) from exc


@app.get("/api/navigation")
def navigation():
    return load("navigation.json")


@app.get("/api/furniture")
def furniture():
    p = DATA / "furniture.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else []


@app.get("/api/furniture.glb")
def furniture_glb():
    p = DATA / "furniture.glb"
    if not p.exists():
        raise HTTPException(404, "furniture.glb not generated yet (run Backend/tools/extract_furniture.py)")
    return FileResponse(p, media_type="model/gltf-binary")


def optional_json(name: str, empty):
    p = DATA / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else empty


@app.get("/api/round")
def patrol_round():
    """Automatic patrol route (Backend/tools/build_round.py). 404 until it has been generated."""
    p = DATA / "round.json"
    if not p.exists():
        raise HTTPException(404, "round.json missing. Run: python Backend/tools/build_round.py")
    return json.loads(p.read_text(encoding="utf-8"))


# ---------------------------------------------------------------- Phase 2.2: building review (door / stair types)
# The ONLY file the UI writes is building_review.json (backup: building_review.backup.json). Everything else stays read-only.
# Door types   : normal (any room / room-in-room / room->corridor door), main_entrance (main entrance & exit, escape priority 2),
#                escape_stair_door (door into an escape stair, priority 1), escape_exit (street exit at the foot of an escape stair, priority 1),
#                ignore (not a real door).
# Stair types  : regular (normal stair, ends at the ground floor), escape (enclosed, door-closed, ends directly on the street), ignore.
DoorType = Literal["normal", "main_entrance", "escape_stair_door", "escape_exit", "ignore"]
StairType = Literal["regular", "escape", "ignore"]
POLICY = {"exit_priority": [["escape_exit", "escape_stair_door"], ["main_entrance"]],
          "note": "Emergency: everybody heads for the escape stairs / their street exit first (priority 1); the main entrance is priority 2."}


class DoorReview(BaseModel):
    type: DoorType
    note: str = ""


class StairReview(BaseModel):
    type: StairType
    connects_floors: list[str] = []
    note: str = ""


class Manual(BaseModel):
    id: str
    kind: Literal["door", "stair"]
    floor: str
    position: list[float]


class FloorReview(BaseModel):
    confirmed: bool


class Validation(BaseModel):
    doors: dict[str, DoorReview] = {}
    stairs: dict[str, StairReview] = {}
    manual: list[Manual] = []
    floors: dict[str, FloorReview] = {}


class VisionFrame(BaseModel):
    camera_id: str
    jpeg: str


class EvacuationRequest(BaseModel):
    x: float
    y: float
    floor: str = "floor-1"
    event_id: str = "operator-fire"
    algorithm: Literal["BFS", "Dijkstra", "A*", "Greedy"] = "A*"
    blocked_cells: list[list[float]] = Field(default_factory=list)
    hazard_floor: Optional[str] = None
    hazard_version: Optional[int] = None


class HazardUpdateRequest(BaseModel):
    floor: str
    blocked_cells: list[list[float]]
    version: int
    t: float


def _require_local_desktop(request: Request):
    if request.client and request.client.host not in {"127.0.0.1", "::1", "localhost", "testclient"}:
        raise HTTPException(403, "FDS process controls are available only from the AEGIS host")


def _review():
    p = DATA / "building_review.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"version": 2, "doors": {}, "stairs": {}, "manual": [], "floors": {}}


@app.get("/api/validation")
def validation():
    nav = load("navigation.json")
    idx = element_index()
    entrances = {e["door"]: e["id"] for e in optional_json("entrances.json", {"entrances": []})["entrances"]}
    doors = []
    for d in nav["doors"]:
        m = idx.get(d["id"], {})
        bb = m.get("bbox")
        width = round(max(bb[1][0] - bb[0][0], bb[1][1] - bb[0][1]), 2) if bb else None
        doors.append({**d, "name": m.get("name"), "width_m": width, "entrance_candidate": entrances.get(d["id"])})
    return {"doors": doors, "stairs": nav["stairs"], "confirmed": _review(), "policy": POLICY,
            "floors": load("building_metadata.json")["floors"]}


@app.put("/api/validation")
def save_validation(v: Validation):
    nav = load("navigation.json")
    floor_ids = {f["id"] for f in load("building_metadata.json")["floors"]}
    man_d = {m.id for m in v.manual if m.kind == "door"}
    man_s = {m.id for m in v.manual if m.kind == "stair"}
    door_ids = {d["id"] for d in nav["doors"]} | man_d
    stair_ids = {s["id"] for s in nav["stairs"]} | man_s
    bad = [k for k in v.doors if k not in door_ids] + [k for k in v.stairs if k not in stair_ids] + [k for k in v.floors if k not in floor_ids]
    bad += [m.id for m in v.manual if m.floor not in floor_ids or len(m.position) != 2]
    for s in v.stairs.values():
        bad += [f for f in s.connects_floors if f not in floor_ids]
    if bad:
        raise HTTPException(422, f"unknown ids: {bad[:5]}")
    p = DATA / "building_review.json"
    if p.exists():
        (DATA / "building_review.backup.json").write_bytes(p.read_bytes())
    doc = {"version": 2, "updated": datetime.now(timezone.utc).isoformat(timespec="seconds"), "policy": POLICY, **v.model_dump()}
    tmp = DATA / "building_review.json.tmp"
    tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8"); os.replace(tmp, p)
    return {"ok": True, "updated": doc["updated"], "doors": len(v.doors), "stairs": len(v.stairs), "manual": len(v.manual)}


# ---------------------------------------------------------------- Phase 3: human simulation (JuPedSim)
ROOT = Path(__file__).resolve().parents[2]


def _engine_python():
    """Return only the pinned Python/JuPedSim runtime required by live simulation."""
    py = ROOT / ".venv_jupedsim2" / "Scripts" / "python.exe"
    if not py.is_file():
        return None
    try:
        probe = subprocess.run(
            [str(py), "-c", "import sys,jupedsim; print(f'{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}|{jupedsim.__version__}')"],
            capture_output=True, text=True, timeout=30,
        )
        if probe.returncode == 0 and probe.stdout.strip() == "3.13.9|2.0.0":
            return str(py)
    except Exception:
        pass
    return None


@app.get("/api/simulation")
def simulation():
    p = DATA / "simulation.json"
    if not p.exists():
        raise HTTPException(404, "no simulation yet: press Start simulation (or run Backend/tools/run_simulation.py)")
    return FileResponse(p, media_type="application/json")


@app.post("/api/simulation/run")
def simulation_run(agents: int = 200, seed: Optional[int] = None):
    if not (DATA / "walkable.json").exists():
        raise HTTPException(409, "walkable.json missing: run  python Backend/tools/build_walkable.py")
    py = _engine_python()
    if not py:
        raise HTTPException(500, "Required runtime unavailable: .venv_jupedsim2 must use Python 3.13.9 and JuPedSim 2.0.0")
    seed = int(time.time()) % 100000 if seed is None else seed
    r = subprocess.run([py, str(ROOT / "Backend" / "tools" / "run_simulation.py"), "--agents", str(max(10, min(agents, 600))), "--seed", str(seed)], capture_output=True, text=True, timeout=900, cwd=str(ROOT))
    if r.returncode != 0:
        raise HTTPException(500, "engine failed: " + (r.stderr or r.stdout)[-600:])
    return {"ok": True, "seed": seed, "result": json.loads((DATA / "simulation.json").read_text(encoding="utf-8"))["result"]}



@app.get("/api/cctv")
def cctv():
    """Fixed CCTV camera layout (Backend/tools/build_cameras.py): room + corridor + outdoor cameras."""
    return optional_json("cctv_cameras.json", {"cameras": []})


@app.get("/api/cameras")
def cameras():
    """Corridor cameras (room cameras are derived in the browser from rooms.json)."""
    return optional_json("cameras.json", {"corridor_cameras": []})


@app.get("/api/colors")
def colors():
    """Real IFC surface colours {GlobalId: [r,g,b,a]} (Backend/tools/extract_colors.py). Optional."""
    return optional_json("colors.json", {})


@app.get("/api/model.glb")
def model():
    p = DATA / "building.glb"
    if not p.exists():
        raise HTTPException(503, "building.glb missing")
    return FileResponse(p, media_type="model/gltf-binary")


# ---------------------------------------------------------------- Phase 3.1: LIVE human simulation (JuPedSim engine process -> SQLite -> 3D viewer)
DB_PATH = DATA.parent / "aegis.db"
FRONT = Path(__file__).resolve().parents[2] / "Frontend"


def _db(wal=False):
    c = sqlite3.connect(str(DB_PATH), timeout=30)
    c.executescript("""
        CREATE TABLE IF NOT EXISTS sim_runs(id INTEGER PRIMARY KEY AUTOINCREMENT, started TEXT, ended TEXT, agents INTEGER, engine TEXT, seed INTEGER);
        CREATE TABLE IF NOT EXISTS sim_people(run_id INTEGER, idx INTEGER, name TEXT, floor TEXT, room TEXT, room_name TEXT, character TEXT, PRIMARY KEY(run_id, idx));
        CREATE TABLE IF NOT EXISTS sim_positions(run_id INTEGER, t REAL, idx INTEGER, x REAL, y REAL, z REAL, yaw REAL, state TEXT);
        CREATE INDEX IF NOT EXISTS ix_sim_pos ON sim_positions(run_id, idx, t);
        CREATE INDEX IF NOT EXISTS ix_sim_pos_t ON sim_positions(run_id, t);""")
    db_module.migrate_connection(c)
    if wal:
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA synchronous=NORMAL")
    return c


def _frame_path(image_path: str) -> Path:
    root = DATA_ROOT.resolve()
    path = (root / image_path).resolve()
    if path != root and root not in path.parents:
        raise HTTPException(500, "Stored frame path is outside the AEGIS data directory")
    if not path.is_file():
        raise HTTPException(404, "frame image not found")
    return path


@app.get("/api/cameras/{camera_id}/frame")
def camera_frame(camera_id: str, run_id: int, t: float, lighting: Literal["day", "artificial", "dark", "night"] = "day",
                 render_mode: Literal["clean", "cctv-look", "dark-reference"] = "clean"):
    """Return the closest stored image at or before a requested simulation time."""
    connection = db_module.connect(DB_PATH)
    try:
        row = connection.execute(
            "SELECT t,lighting,image_path FROM frame WHERE run_id=? AND camera_id=? "
            "AND lighting=? AND t<=? ORDER BY t DESC LIMIT 1",
            (run_id, camera_id, lighting, t),
        ).fetchone()
        if row is not None and render_mode != "clean":
            variant = connection.execute(
                "SELECT image_path FROM frame_variant WHERE run_id=? AND camera_id=? AND t=? "
                "AND lighting=? AND render_mode=?",
                (run_id, camera_id, row["t"], lighting, render_mode),
            ).fetchone()
            image_path = variant["image_path"] if variant else None
        else:
            image_path = row["image_path"] if row else None
    finally:
        connection.close()
    if row is None or not image_path:
        raise HTTPException(404, "no captured frame at or before the requested simulation time")
    return FileResponse(_frame_path(image_path), media_type="image/jpeg", headers={
        "X-AEGIS-Run-Id": str(run_id), "X-AEGIS-Camera-Id": camera_id,
        "X-AEGIS-Frame-T": str(row["t"]), "X-AEGIS-Lighting": row["lighting"],
        "X-AEGIS-Render-Mode": render_mode,
    })


@app.get("/api/cameras/{camera_id}/frame/truth")
def camera_frame_truth(camera_id: str, run_id: int, t: float,
                       lighting: Literal["day", "artificial", "dark", "night"] = "day"):
    connection = db_module.connect(DB_PATH)
    try:
        frame = connection.execute(
            "SELECT t FROM frame WHERE run_id=? AND camera_id=? AND lighting=? AND t<=? ORDER BY t DESC LIMIT 1",
            (run_id, camera_id, lighting, t),
        ).fetchone()
        if frame is None:
            raise HTTPException(404, "no captured frame at or before the requested simulation time")
        rows = connection.execute(
            "SELECT person_id,bbox,projected_bbox,activity,distance_m,occlusion_ratio,visible,"
            "in_frustum,visible_ratio FROM frame_truth "
            "WHERE run_id=? AND camera_id=? AND t=? AND lighting=? ORDER BY person_id",
            (run_id, camera_id, frame["t"], lighting),
        ).fetchall()
    finally:
        connection.close()
    visible = [row["person_id"] for row in rows if row["visible"]]
    return {"run_id": run_id, "camera_id": camera_id, "t": frame["t"], "lighting": lighting,
            "visible_person_ids": visible,
            "people": [{**dict(row), "bbox": json.loads(row["bbox"]),
                        "projected_bbox": json.loads(row["projected_bbox"])} for row in rows]}


@app.get("/api/cameras/{camera_id}/frames/stream")
async def camera_frames_stream(camera_id: str, request: Request, run_id: int,
                               lighting: Literal["day", "artificial", "dark", "night"] = "day",
                               render_mode: Literal["clean", "cctv-look", "dark-reference"] = "clean"):
    """Stream a completed camera replay as ordered MJPEG parts."""
    connection = db_module.connect(DB_PATH)
    try:
        rows = connection.execute(
            "SELECT t,image_path FROM frame WHERE run_id=? AND camera_id=? AND lighting=? ORDER BY t",
            (run_id, camera_id, lighting),
        ).fetchall()
        if render_mode != "clean":
            variants = connection.execute(
                "SELECT t,image_path FROM frame_variant WHERE run_id=? AND camera_id=? AND lighting=? "
                "AND render_mode=? ORDER BY t",
                (run_id, camera_id, lighting, render_mode),
            ).fetchall()
            variant_paths = {row["t"]: row["image_path"] for row in variants}
            rows = [dict(row) | {"image_path": variant_paths[row["t"]]}
                    for row in rows if row["t"] in variant_paths]
    finally:
        connection.close()
    if not rows:
        raise HTTPException(404, "no captured frames for this camera and run")

    async def parts():
        for row in rows:
            if await request.is_disconnected():
                break
            path = _frame_path(row["image_path"])
            image = path.read_bytes()
            headers = (f"Content-Type: image/jpeg\r\nContent-Length: {len(image)}\r\n"
                       f"X-AEGIS-Frame-T: {row['t']}\r\n\r\n").encode("ascii")
            yield b"--frame\r\n" + headers + image + b"\r\n"
        yield b"--frame--\r\n"

    return StreamingResponse(parts(), media_type="multipart/x-mixed-replace; boundary=frame",
                             headers={"X-AEGIS-Run-Id": str(run_id), "X-AEGIS-Camera-Id": camera_id})


def _characters():
    """Web characters (.glb) found in Frontend/dist/agents3d or Frontend/public/agents3d"""
    for d in (DIST / "agents3d", FRONT / "public" / "agents3d"):
        if d.exists():
            fs = sorted(x.name for x in d.glob("*.glb"))
            if fs:
                return fs
    return []


class YoloHub:
    """Keeps the local person/fire models warm in their dedicated environment."""
    def __init__(self):
        self.proc = None
        self.lock = threading.Lock()
        self.request_id = 0

    def stop(self):
        proc, self.proc = self.proc, None
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=5)
            except Exception:
                proc.kill()

    def _start(self):
        py = ROOT / ".venv_vision" / "Scripts" / "python.exe"
        worker = ROOT / "Backend" / "tools" / "yolo_worker.py"
        if not py.is_file() or not worker.is_file():
            raise HTTPException(503, "Local YOLO runtime or worker is missing")
        for weight in (ROOT / "Human-Detector" / "yolov8n.pt",
                       ROOT / "Fire-and-Smoke-Detection" / "runs" / "detect" / "train" / "weights" / "best.pt"):
            if not weight.is_file():
                raise HTTPException(503, f"YOLO weights missing: {weight.name}")
        self.proc = subprocess.Popen([str(py), "-u", str(worker)], stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                     text=True, encoding="utf-8", errors="replace", bufsize=1,
                                     cwd=str(ROOT))
        ready = self.proc.stdout.readline()
        try:
            message = json.loads(ready)
        except Exception as exc:
            self.stop()
            raise HTTPException(503, "YOLO worker failed while loading local models") from exc
        if message.get("type") != "ready":
            self.stop()
            raise HTTPException(503, message.get("message", "YOLO worker did not become ready"))

    def detect(self, jpeg, camera_id):
        if len(jpeg) > 700_000:
            raise HTTPException(413, "Camera frame is too large")
        with self.lock:
            if self.proc is None or self.proc.poll() is not None:
                self._start()
            self.request_id += 1
            request_id = self.request_id
            try:
                self.proc.stdin.write(json.dumps({"request_id": request_id, "jpeg": jpeg}, separators=(",", ":")) + "\n")
                self.proc.stdin.flush()
                result = json.loads(self.proc.stdout.readline())
            except Exception as exc:
                self.stop()
                raise HTTPException(503, f"YOLO inference failed: {exc}") from exc
            if result.get("request_id") != request_id:
                raise HTTPException(503, "YOLO response did not match the camera frame")
            if result.get("type") == "error":
                raise HTTPException(422, result.get("message", "YOLO could not read this frame"))
            result["camera_id"] = camera_id
            result["models"] = {"people": "yolov8n.pt", "fire_smoke": "Fire-and-Smoke-Detection/best.pt"}
            return result


yolo_hub = YoloHub()


@app.on_event("shutdown")
def stop_yolo_worker():
    yolo_hub.stop()


CAMERA_STATE: dict = {}


def _record_camera_state(camera_id, result):
    dets = result.get("detections") or []
    conf = lambda label: max([float(d.get("confidence", 0)) for d in dets if d.get("label") == label], default=0.0)
    prev = CAMERA_STATE.get(camera_id, {})
    fire, smoke = bool(result.get("fire")), bool(result.get("smoke"))
    CAMERA_STATE[camera_id] = {
        "people": sum(1 for d in dets if d.get("label") == "person"), "fire": fire, "smoke": smoke,
        "fire_confidence": round(conf("fire"), 3), "smoke_confidence": round(conf("smoke"), 3),
        "latched_hazard": bool(prev.get("latched_hazard")) or fire or smoke,
        "first_hazard_at": prev.get("first_hazard_at") or (time.time() if (fire or smoke) else None),
        "updated": time.time(), "frames": int(prev.get("frames", 0)) + 1,
    }


@app.post("/api/vision/detect")
def vision_detect(frame: VisionFrame):
    result = yolo_hub.detect(frame.jpeg, frame.camera_id)
    try:
        _record_camera_state(frame.camera_id, result)
    except Exception:
        pass
    return result


@app.post("/api/region_state/reset")
def region_state_reset():
    CAMERA_STATE.clear()
    return {"ok": True}


@app.get("/api/region_state")
def region_state():
    """Latest camera-AI (YOLO) result for every CCTV camera and an aggregate per room.
    people = YOLO person boxes; fire / smoke = YOLO fire-smoke model; cameras never inspected are listed as inspected=false."""
    cams = optional_json("cctv_cameras.json", {"cameras": []}).get("cameras", [])
    now = time.time(); rows = []; rooms = {}
    for c in cams:
        s = CAMERA_STATE.get(c["id"])
        row = {"camera_id": c["id"], "name": c.get("name"), "floor": c.get("floor"), "room": c.get("room"), "inspected": s is not None,
               "people": s["people"] if s else None, "fire": s["fire"] if s else None, "smoke": s["smoke"] if s else None,
               "confidence": max(s["fire_confidence"], s["smoke_confidence"]) if s else None,
               "hazard_ever_seen": bool(s and s["latched_hazard"]), "age_s": round(now - s["updated"], 1) if s else None}
        rows.append(row)
        r = rooms.setdefault(c.get("room") or c["id"], {"room": c.get("room"), "floor": c.get("floor"), "cameras_total": 0, "cameras_inspected": 0,
                                                         "people": 0, "fire": False, "smoke": False, "fire_detected": False, "confidence": 0.0})
        r["cameras_total"] += 1
        if s:
            r["cameras_inspected"] += 1; r["people"] = max(r["people"], s["people"])
            r["fire"] = r["fire"] or s["fire"]; r["smoke"] = r["smoke"] or s["smoke"]
            r["fire_detected"] = r["fire_detected"] or s["latched_hazard"]
            r["confidence"] = round(max(r["confidence"], s["fire_confidence"], s["smoke_confidence"]), 3)
    inspected = [r for r in rows if r["inspected"]]
    return {"time": datetime.now(timezone.utc).isoformat(), "fire_detected": any(r["hazard_ever_seen"] for r in rows),
            "cameras_total": len(rows), "cameras_inspected": len(inspected), "rooms": sorted(rooms.values(), key=lambda r: str(r["room"])), "cameras": rows}


class SimHub:
    def __init__(self):
        self.proc = None; self.hello = None; self.hello_json = None; self.run_seq = 0; self.frame = None; self.seq = 0
        self.run_id = None; self.rows = 0; self.person_state_rows = 0; self.error = None; self.t = 0.0
        self.route_state = {"active": False, "routes": []}
        self.mode = None; self.summary = None; self.topology = None; self.stderr_tail = []; self.lock = threading.Lock()
        self.reader_thread = self.writer_thread = None
        self.persist_hz = 5.0; self.write_queue = None; self.run_ready = None
        self.queue_max = 0; self.queue_full = 0; self.dropped_writes = 0
        self.delayed_batches = 0; self.max_write_delay = 0.0; self.person_state_frames = 0

    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def evacuate(self, event):
        if not self.running():
            raise HTTPException(409, "Start the live simulation before requesting evacuation")
        payload = {"type": "evacuate", "x": event.x, "y": event.y, "floor": event.floor,
                   "event_id": event.event_id, "algorithm": "A*", "blocked_cells": event.blocked_cells,
                   "hazard_floor": event.hazard_floor, "hazard_version": event.hazard_version}
        try:
            with self.lock:
                self.proc.stdin.write(json.dumps(payload, separators=(",", ":")) + "\n")
                self.proc.stdin.flush()
        except Exception as exc:
            raise HTTPException(503, f"Could not send evacuation event to JuPedSim: {exc}") from exc
        return {"ok": True, "run_id": self.run_id, "assigned": len((self.hello or {}).get("people", [])),
                "algorithm": "A*", "route_planning": "external A* per-floor grid plus verified stair/exit graph"}

    def update_hazards(self, update):
        if not self.running():
            return {"ok": False, "reason": "simulation_not_running"}
        payload = {"type": "hazard_update", "floor": update.floor, "blocked_cells": update.blocked_cells,
                   "version": update.version, "t": update.t}
        with self.lock:
            self.proc.stdin.write(json.dumps(payload, separators=(",", ":")) + "\n")
            self.proc.stdin.flush()
        return {"ok": True, "version": update.version, "blocked_cells": len(update.blocked_cells)}

    def stop(self):
        with self.lock:
            if self.proc is not None and self.proc.poll() is None:
                self.proc.terminate()
                try:
                    self.proc.wait(timeout=5)
                except Exception:
                    self.proc.kill()
            self.proc = None
        self.route_state = {"active": False, "routes": []}
        for th in (self.reader_thread, self.writer_thread):
            if th and th is not threading.current_thread():
                th.join(timeout=10)

    def start(self, agents, seed, mode="daily", speed=0.7, max_seconds=0, persist_hz=5.0):
        self.stop()
        self.route_state = {"active": False, "routes": []}
        py = _engine_python()
        if not py:
            raise HTTPException(500, "Required runtime unavailable: .venv_jupedsim2 must use Python 3.13.9 and JuPedSim 2.0.0")
        if not (DATA / "walkable.json").exists():
            raise HTTPException(409, "walkable.json missing: run  python Backend/tools/build_walkable.py")
        if mode not in ("daily", "wander") or speed <= 0 or max_seconds < 0 or not 1 <= persist_hz <= 10:
            raise HTTPException(422, "mode must be daily or wander, speed must be positive, max_seconds nonnegative, persist_hz in [1,10]")
        self.hello = self.hello_json = self.frame = None; self.error = None; self.rows = 0; self.person_state_rows = 0
        self.t = 0.0; self.stderr_tail = []; self.seq = 0; self.run_id = None
        self.mode = mode; self.summary = self.topology = None
        self.persist_hz = float(persist_hz); self.write_queue = queue.Queue(maxsize=1024); self.run_ready = threading.Event()
        self.queue_max = self.queue_full = self.dropped_writes = self.delayed_batches = self.person_state_frames = 0
        self.max_write_delay = 0.0
        command = [py, "-u", str(ROOT / "Backend" / "tools" / "sim_engine.py"), "--agents", str(agents),
                   "--seed", str(seed), "--mode", mode, "--speed", str(speed)]
        if max_seconds:
            command.extend(["--max-seconds", str(max_seconds)])
        proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", bufsize=1, cwd=str(ROOT))
        self.proc = proc
        self.writer_thread = threading.Thread(target=self._write, daemon=True)
        self.writer_thread.start()
        self.reader_thread = threading.Thread(target=self._read, args=(proc,), daemon=True)
        self.reader_thread.start()
        threading.Thread(target=self._drain, args=(proc,), daemon=True).start()
        t0 = time.time()
        while time.time() - t0 < 90 and not self.run_ready.is_set() and self.error is None and proc.poll() is None:
            time.sleep(0.1)
        if self.error or self.hello is None or self.run_id is None:
            msg = self.error or ("engine stopped: " + " | ".join(self.stderr_tail[-3:]))
            self.stop(); raise HTTPException(500, msg)
        return {"run_id": self.run_id, "engine": self.hello["engine"], "agents": len(self.hello["people"]),
                "mode": mode, "floor": self.hello.get("floor"), "floors": self.hello.get("floors", []),
                "topology": self.topology, "persist_hz": self.persist_hz}

    def _drain(self, proc):
        for line in proc.stderr:
            self.stderr_tail = (self.stderr_tail + [line.strip()])[-20:]

    def _read(self, proc):
        frames = 0
        try:
            for line in proc.stdout:
                line = line.strip()
                if not line:
                    continue
                if line.startswith('{"type":"frame"'):
                    self.frame = line; self.seq += 1; frames += 1
                    f = json.loads(line); self.t = f["t"]
                    if "routes" in f:
                        self.route_state = {**self.route_state, "active": bool(f["routes"]),
                                            "routes": f["routes"], "sim_t": f["t"]}
                    self._enqueue(("frame", f, frames, time.monotonic()))
                elif line.startswith('{"type":"hello"'):
                    h = json.loads(line); chars = _characters()
                    for i, q in enumerate(h["people"]):
                        q["character"] = chars[i % len(chars)] if chars else None
                    self._enqueue(("hello", h, None, time.monotonic()))
                elif line.startswith('{"type":"error"'):
                    self.error = json.loads(line).get("message", "engine error")
                elif line.startswith('{"type":"summary"'):
                    self.summary = json.loads(line)
                elif line.startswith('{"type":"event"'):
                    event = json.loads(line)
                    if event.get("event") == "evacuation_started":
                        self.route_state = {"active": True, **event, "run_id": self.run_id,
                                            "updated_at": datetime.now(timezone.utc).isoformat()}
                    elif event.get("event") == "evacuation_routes_updated":
                        route_map = {r.get("idx"): r for r in self.route_state.get("routes", [])}
                        for route in event.get("routes", []):
                            if route.get("status") in ("arrived", "completed"):
                                route_map.pop(route.get("idx"), None)
                            else:
                                route_map[route.get("idx")] = route
                        self.route_state.update({"routes": list(route_map.values()), "hazard_version": event.get("hazard_version"),
                            "hazard_status": event.get("hazard_status"), "updated_at": datetime.now(timezone.utc).isoformat()})
        except Exception as e:                                               # noqa
            self.error = self.error or f"reader: {e}"
        finally:
            if self.write_queue is not None:
                self._enqueue(("end", None, None, time.monotonic()))

    def _enqueue(self, item):
        if self.write_queue.full():
            self.queue_full += 1
        self.write_queue.put(item)
        self.queue_max = max(self.queue_max, self.write_queue.qsize())

    def _write(self):
        db = _db(wal=True)
        zmap = {}; floors = {}; last_bucket = 0
        try:
            while True:
                kind, payload, frame_no, queued_at = self.write_queue.get()
                delay = time.monotonic() - queued_at
                self.max_write_delay = max(self.max_write_delay, delay)
                if delay > (1.0 / self.persist_hz):
                    self.delayed_batches += 1
                if kind == "end":
                    if self.run_id:
                        db.execute("UPDATE sim_runs SET ended=? WHERE id=? AND ended IS NULL",
                                   (datetime.now(timezone.utc).isoformat(timespec="seconds"), self.run_id)); db.commit()
                    break
                if kind == "hello":
                    h = payload
                    zmap = {q["idx"]: q["z"] for q in h["people"]}; floors = {q["idx"]: q["floor"] for q in h["people"]}
                    cur = db.execute("INSERT INTO sim_runs(started, agents, engine, seed) VALUES (?,?,?,?)",
                                     (datetime.now(timezone.utc).isoformat(timespec="seconds"), len(h["people"]), h["engine"], h.get("seed")))
                    rid = cur.lastrowid
                    db.executemany("INSERT INTO sim_people VALUES (?,?,?,?,?,?,?)",
                                   [(rid, q["idx"], q["name"], q["floor"], q["room"], q["room_name"], q["character"]) for q in h["people"]])
                    db.executemany("INSERT INTO person(run_id,person_id,character,profile,spawn_region) VALUES (?,?,?,?,?)",
                                   [(rid, f"sim:{rid}:{q['idx']}", q["character"], json.dumps({"mode": h.get("mode", "wander")}, separators=(",", ":")), q["room"]) for q in h["people"]])
                    db.commit(); h["run_id"] = rid; self.run_id = rid; self.mode = h.get("mode", "wander")
                    self.topology = h.get("topology"); self.hello = h
                    self.hello_json = json.dumps(h, separators=(",", ":")); self.run_seq += 1; self.run_ready.set()
                    continue
                f = payload; t = float(f["t"]); bucket = int(t * self.persist_hz + 1e-8)
                persist_state = bucket > last_bucket
                positions_due = frame_no % 5 == 0
                if persist_state:
                    states = [(self.run_id, t, f"sim:{self.run_id}:{p[0]}", p[8] if len(p) > 8 else floors.get(p[0]), p[1], p[2], p[3],
                               p[7] if len(p) > 7 else None, p[6] if len(p) > 6 else ("walking" if p[4] == 0 else "idle"),
                               p[5] if len(p) > 5 else ("walk" if p[4] == 0 else "idle")) for p in f["p"]]
                    db.executemany("INSERT OR REPLACE INTO person_state(run_id,t,person_id,floor,x,y,heading,speed,state,activity) VALUES (?,?,?,?,?,?,?,?,?,?)", states)
                    self.person_state_rows += len(states); self.person_state_frames += 1; last_bucket = bucket
                if positions_due:
                    positions = [(self.run_id, t, p[0], p[1], p[2], p[9] if len(p) > 9 else zmap.get(p[0], 0.0), p[3], "walking" if p[4] == 0 else "idle") for p in f["p"]]
                    db.executemany("INSERT INTO sim_positions VALUES (?,?,?,?,?,?,?,?)", positions); self.rows += len(positions)
                if persist_state or positions_due:
                    db.commit()
        except Exception as e:
            self.error = self.error or f"writer: {e}"
            self.run_ready.set()
        finally:
            db.close()


hub = SimHub()


@app.post("/api/sim/start")
def sim_start(agents: int = 30, seed: Optional[int] = None, mode: Literal["daily", "wander"] = "daily",
              speed: float = 0.7, max_seconds: float = 0.0, persist_hz: float = 5.0):
    return hub.start(max(1, min(agents, 300)), int(time.time()) % 100000 if seed is None else seed,
                     mode=mode, speed=speed, max_seconds=max_seconds, persist_hz=persist_hz)


@app.post("/api/sim/stop")
def sim_stop():
    hub.stop(); return {"ok": True}


@app.post("/api/sim/evacuate")
def sim_evacuate(event: EvacuationRequest):
    return hub.evacuate(event)


@app.post("/api/sim/hazards")
def sim_hazard_update(update: HazardUpdateRequest):
    return hub.update_hazards(update)


@app.get("/api/sim/routes")
def sim_routes():
    return hub.route_state


# ---------------------------------------------------------------- Evacuation run (floor 1): one route per person, recorded as a new replayable run
EVAC_DIR = DATA_ROOT / "evac_runs"
_EVAC = {"adapter": None, "building": None, "lock": threading.Lock(), "building_ms": None, "error": None, "building_thread": None}


class EvacPerson(BaseModel):
    idx: int
    x: float
    y: float
    floor: str = "floor-1"
    z: float = 0.0


class EvacRunRequest(BaseModel):
    source_run_id: Optional[int] = None
    people: list[EvacPerson] = Field(default_factory=list)
    fire: dict = Field(default_factory=dict)
    fire_elapsed_s: float = 0.0
    hazard_run: Optional[str] = None
    room: Optional[str] = None


def _evac_adapter():
    with _EVAC["lock"]:
        if _EVAC["adapter"] is None:
            t0 = time.perf_counter()
            try:
                try:
                    from .simple_route_adapter import FloorOneRouteAdapter
                except ImportError:
                    from app.simple_route_adapter import FloorOneRouteAdapter
                _EVAC["adapter"] = FloorOneRouteAdapter(DATA, 0.5)
                _EVAC["building"] = json.loads((DATA / "walkable.json").read_text(encoding="utf-8"))
                _EVAC["building_ms"] = round((time.perf_counter() - t0) * 1000)
                _EVAC["error"] = None
            except Exception as exc:       # reported to the page, never silent
                _EVAC["error"] = f"{type(exc).__name__}: {exc}"
                raise HTTPException(500, f"Route planner could not start: {_EVAC['error']}")
        return _EVAC["adapter"], _EVAC["building"]


@app.get("/api/evac/warmup")
def evac_warmup():
    """builds the floor-1 grid in the background so the Run Evacuation button answers fast"""
    th = _EVAC.get("building_thread")
    if _EVAC["adapter"] is None and not (th and th.is_alive()):
        def work():
            try:
                _evac_adapter()
            except Exception:
                pass
        th = threading.Thread(target=work, daemon=True); _EVAC["building_thread"] = th; th.start()
    return {"ready": _EVAC["adapter"] is not None, "build_ms": _EVAC["building_ms"], "error": _EVAC["error"]}


@app.post("/api/evac/run")
def evac_run_endpoint(req: EvacRunRequest):
    try:
        from . import evac_run as evac_module
    except ImportError:
        from app import evac_run as evac_module
    adapter, walkable = _evac_adapter()
    rid_h, _, hazard = _hazard(req.hazard_run, req.room or req.fire.get("roomId") or None)
    c = _db()
    try:
        src = req.source_run_id or c.execute("SELECT MAX(id) FROM sim_runs").fetchone()[0]
        people = [p.model_dump() if hasattr(p, "model_dump") else p.dict() for p in req.people]
        if not people:
            rows = c.execute("""SELECT person_id, floor, x, y FROM person_state WHERE run_id=? AND t=(SELECT MAX(t) FROM person_state WHERE run_id=?)""", (src, src)).fetchall()
            zs = {r[0]: r[1] for r in c.execute("SELECT idx, z FROM sim_positions WHERE run_id=? ORDER BY t", (src,))}
            people = [{"idx": int(str(r[0]).split(":")[-1]), "floor": r[1], "x": r[2], "y": r[3], "z": zs.get(int(str(r[0]).split(":")[-1]), 0.0)} for r in rows]
        if not people:
            raise HTTPException(400, "no people to evacuate (start the simulation first)")
        t0 = time.perf_counter()
        result = evac_module.run_evacuation(adapter, walkable, hazard, people, fire_elapsed_s=float(req.fire_elapsed_s or 0.0))
        total = round(time.perf_counter() - t0, 2)
        result["stats"]["total_seconds"] = total
        result["stats"]["hazard_run"] = rid_h
        rid = evac_module.store_run(c, src, result, req.fire, {})
    finally:
        c.close()
    evac_input = {"run_id": rid, "source_run_id": src, "fire": req.fire, "fire_elapsed_s": req.fire_elapsed_s, "hazard_run": rid_h,
                  "hazard_meta": hazard["meta"], "people": people}
    folder = evac_module.save_files(EVAC_DIR, rid, result, evac_input)
    exits = [{"id": e["id"], "x": e["position"][0], "y": e["position"][1], "floor": "floor-1"} for e in adapter.exits]
    return {"run_id": rid, "stats": result["stats"], "folder": str(folder), "exits": exits,
            "assembly": [{"id": a["id"], "name": a.get("name"), "x": a["center"][0], "y": a["center"][1], "radius": a.get("radius", 4.0)} for a in walkable.get("assembly_points", [])]}


def _evac_file(run_id: int, name: str):
    f = EVAC_DIR / f"run_{int(run_id)}" / name
    if not f.is_file():
        raise HTTPException(404, f"{name} not found for run {run_id}")
    return FileResponse(f, media_type="application/json")


@app.get("/api/evac/input")
def evac_input(run_id: int):
    return _evac_file(run_id, "evac_input.json")


@app.get("/api/evac/plan")
def evac_plan(run_id: int):
    return _evac_file(run_id, "evac_plan.json")


@app.get("/api/evac/stats")
def evac_stats(run_id: int):
    return _evac_file(run_id, "evac_stats.json")


@app.get("/api/sim/status")
def sim_status():
    return {"running": hub.running(), "run_id": hub.run_id, "engine": (hub.hello or {}).get("engine"),
            "agents": len((hub.hello or {}).get("people", [])), "mode": hub.mode, "t": hub.t,
            "rows_stored": hub.rows, "person_state_rows_stored": hub.person_state_rows,
            "person_state_frames_stored": hub.person_state_frames, "persist_hz": hub.persist_hz,
            "writer_queue_max": hub.queue_max, "writer_queue_full_events": hub.queue_full,
            "writer_dropped_batches": hub.dropped_writes, "writer_delayed_batches": hub.delayed_batches,
            "writer_max_delay_seconds": hub.max_write_delay,
            "summary": hub.summary, "topology": hub.topology, "error": hub.error,
            "stderr": hub.stderr_tail[-3:], "characters": len(_characters()), "db": str(DB_PATH)}


@app.get("/api/characters")
def characters():
    return {"files": _characters()}


@app.get("/api/sim/stream")
async def sim_stream():
    """Server-Sent Events: 'hello' (people, characters) when a run starts, then one frame every 0.1 s"""
    async def gen():
        last, run_seen, idle = -1, -1, 0
        while True:
            if hub.hello_json and hub.run_seq != run_seen:
                run_seen = hub.run_seq; last = -1; yield f"event: hello\ndata: {hub.hello_json}\n\n"
            if hub.frame and hub.seq != last:
                last = hub.seq; idle = 0; yield f"data: {hub.frame}\n\n"
            else:
                idle += 1
                if idle % 300 == 0:
                    yield ": keep-alive\n\n"
            await asyncio.sleep(0.04)
    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/api/sim/replay_stream")
async def sim_replay_stream(run_id: int, rate: float = 1.0, loop: int = 1):
    """Replays a stored run at real speed using the same hello/frame format as the live stream."""
    c = _db()
    ppl = c.execute("SELECT idx, name, floor, room, room_name, character FROM sim_people WHERE run_id=? ORDER BY idx", (run_id,)).fetchall()
    ps = c.execute("SELECT t, person_id, floor, x, y, heading, speed, state, activity FROM person_state WHERE run_id=? ORDER BY t", (run_id,)).fetchall()
    zs = c.execute("SELECT t, idx, z FROM sim_positions WHERE run_id=? ORDER BY t", (run_id,)).fetchall(); c.close()
    if not ppl or not ps:
        raise HTTPException(404, "run has no stored positions")
    zmap = {}
    for t, idx, z in zs:
        zmap[(int(round(t * 2)), idx)] = z
    lastz = {}
    def zof(t, idx):
        k = (int(round(t * 2)), idx)
        if k in zmap: lastz[idx] = zmap[k]
        return lastz.get(idx, 0.0)
    frames, cur_t, cur = [], None, []
    first = {}
    for t, pid, fl, x, y, hd, sp, st, act in ps:
        idx = int(str(pid).split(":")[-1])
        z = zof(t, idx)
        first.setdefault(idx, (x, y, z, fl))
        if cur_t is None or t != cur_t:
            if cur: frames.append((cur_t, cur))
            cur_t, cur = t, []
        cur.append([idx, x, y, hd, 0 if st == "walking" else 1, act, st, sp, fl, z])
    if cur: frames.append((cur_t, cur))
    people = []
    for idx, name, fl, room, rname, ch in ppl:
        x, y, z, f0 = first.get(idx, (0, 0, 0, fl))
        people.append({"idx": idx, "name": name, "floor": f0, "z": z, "x": x, "y": y, "room": room, "room_name": rname, "character": ch})
    hello = json.dumps({"run_id": run_id, "engine": "JuPedSim (replay)", "speed_factor": 1.0, "mode": "replay", "people": people}, separators=(",", ":"))
    async def gen():
        yield f"event: hello\ndata: {hello}\n\n"
        loops = 0
        while True:
            t0 = time.perf_counter(); base = frames[0][0]
            for t, p in frames:
                wait = (t - base) / max(rate, 0.1) - (time.perf_counter() - t0)
                if wait > 0: await asyncio.sleep(wait)
                yield "data: " + json.dumps({"type": "frame", "t": round(t, 2), "p": p}, separators=(",", ":")) + "\n\n"
            loops += 1
            if not loop:
                while True:          # evacuation replays stop on the last frame (everybody at the assembly point)
                    await asyncio.sleep(3600)
            yield f"event: hello\ndata: {hello}\n\n"
    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/api/sim/runs")
def sim_runs():
    c = _db(); rows = c.execute("SELECT id, started, ended, agents, engine, seed FROM sim_runs ORDER BY id DESC LIMIT 50").fetchall(); c.close()
    return [dict(zip(("id", "started", "ended", "agents", "engine", "seed"), r)) for r in rows]


@app.get("/api/sim/people")
def sim_people(run_id: Optional[int] = None):
    c = _db(); rid = run_id or hub.run_id or (c.execute("SELECT MAX(id) FROM sim_runs").fetchone()[0])
    rows = c.execute("SELECT idx, name, floor, room, room_name, character FROM sim_people WHERE run_id=? ORDER BY idx", (rid,)).fetchall(); c.close()
    return {"run_id": rid, "people": [dict(zip(("idx", "name", "floor", "room", "room_name", "character"), r)) for r in rows]}


@app.get("/api/sim/positions")
def sim_positions(run_id: Optional[int] = None, since: float = 0.0, until: Optional[float] = None, limit: int = 5000):
    """stored positions (2 Hz) of a run; the cameras / AI models of the next phase read these"""
    c = _db(); rid = run_id or hub.run_id or (c.execute("SELECT MAX(id) FROM sim_runs").fetchone()[0])
    q, a = "SELECT t, idx, x, y, z, yaw, state FROM sim_positions WHERE run_id=? AND t>=?", [rid, since]
    if until is not None:
        q += " AND t<=?"; a.append(until)
    rows = c.execute(q + " ORDER BY t, idx LIMIT ?", a + [min(limit, 50000)]).fetchall(); c.close()
    return {"run_id": rid, "columns": ["t", "idx", "x", "y", "z", "yaw", "state"], "rows": rows}


@app.get("/api/people")
def people_at_time(t: Optional[float] = None, run_id: Optional[int] = None):
    """Return the latest stored ground-truth state at or before simulation time t."""
    c = _db()
    rid = run_id or hub.run_id or c.execute("SELECT MAX(id) FROM sim_runs").fetchone()[0]
    if rid is None:
        c.close()
        return {"run_id": None, "people": []}
    at = float("inf") if t is None else t
    rows = c.execute("""
        SELECT p.person_id, s.floor, s.x, s.y, s.heading, s.state, s.activity
        FROM person AS p
        LEFT JOIN person_state AS s
          ON s.run_id = p.run_id AND s.person_id = p.person_id
         AND s.t = (SELECT MAX(s2.t) FROM person_state AS s2
                    WHERE s2.run_id = p.run_id AND s2.person_id = p.person_id AND s2.t <= ?)
        WHERE p.run_id = ? ORDER BY p.person_id
    """, (at, rid)).fetchall()
    c.close()
    keys = ("person_id", "floor", "x", "y", "heading", "state", "activity")
    return {"run_id": rid, "people": [dict(zip(keys, row)) for row in rows]}


@app.get("/api/people/{person_id}/track")
def person_track(person_id: str, run_id: Optional[int] = None):
    """Return the stored ground-truth trajectory for one run-scoped person."""
    c = _db()
    if run_id is None and person_id.startswith("sim:"):
        parts = person_id.split(":", 2)
        if len(parts) == 3 and parts[1].isdigit():
            run_id = int(parts[1])
    if run_id is None:
        rows = c.execute("""
            SELECT run_id, t, floor, x, y, heading, speed, state, activity
            FROM person_state WHERE person_id = ? ORDER BY run_id, t
        """, (person_id,)).fetchall()
    else:
        rows = c.execute("""
            SELECT run_id, t, floor, x, y, heading, speed, state, activity
            FROM person_state WHERE run_id = ? AND person_id = ? ORDER BY t
        """, (run_id, person_id)).fetchall()
    c.close()
    keys = ("run_id", "t", "floor", "x", "y", "heading", "speed", "state", "activity")
    return {"person_id": person_id, "track": [dict(zip(keys, row)) for row in rows]}


@app.get("/api/regions/state")
def regions_state(t: Optional[float] = None, run_id: Optional[int] = None):
    """Return each region's latest stored aggregate at or before simulation time t."""
    c = _db()
    rid = run_id or hub.run_id or c.execute("SELECT MAX(id) FROM sim_runs").fetchone()[0]
    if rid is None:
        c.close()
        return {"run_id": None, "regions": []}
    at = float("inf") if t is None else t
    rows = c.execute("""
        SELECT s.run_id, s.region_id, s.t, s.count, s.standing, s.sitting,
               s.lying, s.fire, s.smoke, s.confidence
        FROM region_state AS s
        WHERE s.run_id = ? AND s.t = (
            SELECT MAX(s2.t) FROM region_state AS s2
            WHERE s2.run_id = s.run_id AND s2.region_id = s.region_id AND s2.t <= ?
        ) ORDER BY s.region_id
    """, (rid, at)).fetchall()
    c.close()
    keys = ("run_id", "region_id", "t", "count", "standing", "sitting",
            "lying", "fire", "smoke", "confidence")
    return {"run_id": rid, "regions": [dict(zip(keys, row)) for row in rows]}



if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}")
    def spa(path: str):
        f = DIST / path
        return FileResponse(f if f.is_file() else DIST / "index.html")
