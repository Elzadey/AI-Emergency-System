"""Replay stored person_state rows through the AEGIS Three.js scene and save camera frames.

Example (use a completed run and stored simulation times):
  python Backend/tools/capture_frames.py --run-id 24 --times 1.0 2.0 3.0 \
      --contact-sheet _inspect/phase4-review/run-24-contact-sheet.jpg --measure-live-sim

The script expects an already-running AEGIS web app at --base-url and an installed
Playwright Python package in the interpreter used to invoke this tool. It never starts
or stops /api/sim and never extrapolates outside stored person_state time bounds.
"""
from __future__ import annotations

import argparse
import base64
import json
import math
import os
import queue
import re
import sqlite3
import statistics
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "Backend"
DATA_ROOT = BACKEND / "data"
REVIEW_CAMERA_EXCLUSIONS = {"cam-room-1-001"}  # reviewed as a roof/outside view
sys.path.insert(0, str(BACKEND))
from app.frame_capture import frame_class_balance, person_in_camera, person_states_at, select_camera_subset  # noqa: E402


def read_cameras(path: Path) -> list[dict]:
    cameras = json.loads(path.read_text(encoding="utf-8")).get("cameras", [])
    if not cameras:
        raise RuntimeError(f"no reviewed camera records in {path}")
    return cameras


def frame_db_ready(connection: sqlite3.Connection) -> None:
    row = connection.execute("SELECT 1 FROM schema_version WHERE version=3").fetchone()
    if not row:
        raise RuntimeError("Phase 4 migration 003 is missing; back up aegis.db and run the migration first")


def choose_cameras(cameras: list[dict], snapshots: dict[float, list[dict]], args) -> list[dict]:
    by_id = {camera["id"]: camera for camera in cameras}
    if args.camera_ids:
        excluded = [camera_id for camera_id in args.camera_ids if camera_id in REVIEW_CAMERA_EXCLUSIONS]
        if excluded:
            raise ValueError(f"review-excluded cameras: {', '.join(excluded)}")
        missing = [camera_id for camera_id in args.camera_ids if camera_id not in by_id]
        if missing:
            raise ValueError(f"camera IDs are not in cctv_cameras.json: {', '.join(missing)}")
        selected = [by_id[camera_id] for camera_id in args.camera_ids]
        for camera in selected:
            if camera.get("floor") == "outdoor" and not any(
                person_in_camera(person, camera) for states in snapshots.values() for person in states
            ):
                raise ValueError(f"{camera['id']} has no person in view in the requested replay times")
        return selected
    return select_camera_subset([c for c in cameras if c["id"] not in REVIEW_CAMERA_EXCLUSIONS],
                                snapshots, limit=args.camera_limit, floor="floor-1")


def sanitize_camera_id(camera_id: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", camera_id)
    if not safe or safe in (".", ".."):
        raise ValueError(f"unsafe camera ID {camera_id!r}")
    return safe


def image_relative_path(run_id: int, camera_id: str, t: float, lighting: str, mode: str, data_root: Path) -> str:
    safe_t = f"{t:012.3f}".replace(".", "p")
    path = (data_root.relative_to(DATA_ROOT.resolve()) / "frames" / f"run-{run_id}" / mode /
            sanitize_camera_id(camera_id) / f"t-{safe_t}-{lighting}.jpg")
    return path.as_posix()


class FrameWriter:
    """Bounded image/SQLite writer with one connection owned by the writer thread."""
    def __init__(self, db_path: Path, data_root: Path, limit: int = 4):
        self.db_path = db_path; self.data_root = data_root
        self.queue: queue.Queue = queue.Queue(maxsize=limit); self.limit = limit
        self.queue_peak = 0; self.rows_written = 0; self.frames_written = 0
        self.write_ms: list[float] = []; self.disk_bytes = 0; self.error: str | None = None
        self.lock = threading.Lock()
        self.thread = threading.Thread(target=self._run, name="aegis-frame-writer", daemon=True)

    def start(self) -> None:
        self.thread.start()

    def submit(self, item: dict) -> None:
        while True:
            if self.error:
                raise RuntimeError(self.error)
            try:
                self.queue.put(item, timeout=0.2)
                with self.lock:
                    self.queue_peak = max(self.queue_peak, self.queue.qsize())
                return
            except queue.Full:
                continue

    def close(self) -> None:
        if not self.thread.is_alive():
            while True:
                try:
                    self.queue.get_nowait(); self.queue.task_done()
                except queue.Empty:
                    break
            self.queue.join()
            if self.error:
                raise RuntimeError(self.error)
            return
        if self.thread.is_alive():
            while True:
                try:
                    self.queue.put(None, timeout=0.2)
                    break
                except queue.Full:
                    if not self.thread.is_alive():
                        break
        self.queue.join(); self.thread.join(timeout=60)
        if self.thread.is_alive():
            raise RuntimeError("frame writer did not finish")
        if self.error:
            raise RuntimeError(self.error)

    def _run(self) -> None:
        connection = None
        try:
            connection = sqlite3.connect(str(self.db_path), timeout=30)
            connection.execute("PRAGMA foreign_keys=ON")
            while True:
                item = self.queue.get()
                try:
                    if item is None:
                        return
                    started = time.perf_counter()
                    target = self.data_root / item["image_path"]
                    target.parent.mkdir(parents=True, exist_ok=True)
                    temporary = target.with_name(target.name + f".{threading.get_ident()}.tmp")
                    temporary.write_bytes(item["jpeg"])
                    os.replace(temporary, target)
                    camera = item["camera"]
                    regions = camera.get("covers_rooms") or ([camera["room"]] if camera.get("room") else [])
                    connection.execute(
                        "INSERT OR IGNORE INTO camera(run_id,camera_id,pose,fov,region_ids) VALUES (?,?,?,?,?)",
                        (item["run_id"], item["camera_id"],
                         json.dumps({"pos": camera["pos"], "target": camera["target"]}, separators=(",", ":")),
                         camera.get("fov"), json.dumps(regions, separators=(",", ":"))),
                    )
                    connection.execute(
                        "INSERT INTO frame(run_id,camera_id,t,lighting,image_path) VALUES (?,?,?,?,?) "
                        "ON CONFLICT(run_id,camera_id,t,lighting) DO UPDATE SET "
                        "image_path=COALESCE(excluded.image_path,frame.image_path)",
                        (item["run_id"], item["camera_id"], item["t"], item["lighting"],
                         item["image_path"] if item["render_mode"] == "clean" else None),
                    )
                    if item["render_mode"] != "clean":
                        connection.execute(
                            "INSERT INTO frame_variant(run_id,camera_id,t,lighting,render_mode,image_path) "
                            "VALUES (?,?,?,?,?,?) ON CONFLICT(run_id,camera_id,t,lighting,render_mode) "
                            "DO UPDATE SET image_path=excluded.image_path",
                            (item["run_id"], item["camera_id"], item["t"], item["lighting"],
                             item["render_mode"], item["image_path"]),
                        )
                    truth_rows = [(item["run_id"], item["camera_id"], item["t"], item["lighting"],
                                   person["person_id"], json.dumps(person["bbox"], separators=(",", ":")),
                                   person.get("activity"), person["distance_m"], person["occlusion_ratio"],
                                   int(bool(person["visible"])), int(bool(person.get("in_frustum", True))),
                                   float(person.get("visible_ratio", 0.0)),
                                   json.dumps(person.get("projected_bbox", []), separators=(",", ":")))
                                  for person in item["truth"]]
                    connection.executemany(
                        "INSERT OR REPLACE INTO frame_truth(run_id,camera_id,t,lighting,person_id,bbox,activity," 
                        "distance_m,occlusion_ratio,visible,in_frustum,visible_ratio,projected_bbox) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", truth_rows,
                    )
                    connection.commit()
                    elapsed = (time.perf_counter() - started) * 1000
                    with self.lock:
                        self.frames_written += 1; self.rows_written += len(truth_rows)
                        self.write_ms.append(elapsed); self.disk_bytes += target.stat().st_size
                except Exception as exc:  # preserve the failure for the producer thread
                    if connection is not None:
                        connection.rollback()
                    self.error = f"frame writer: {type(exc).__name__}: {exc}"
                finally:
                    self.queue.task_done()
        finally:
            if connection is not None:
                connection.close()


def _sim_status(url: str) -> dict | None:
    try:
        with urllib.request.urlopen(url.rstrip("/") + "/api/sim/status", timeout=3) as response:
            return json.loads(response.read().decode("utf-8"))
    except (OSError, urllib.error.URLError, json.JSONDecodeError):
        return None


def _rate(samples: list[tuple[float, float]]) -> float | None:
    if len(samples) < 2:
        return None
    elapsed = samples[-1][0] - samples[0][0]
    if elapsed <= 0:
        return None
    return (samples[-1][1] - samples[0][1]) / elapsed


def _live_monitor(url: str, stop: threading.Event, samples: list[tuple[float, float]]) -> None:
    while not stop.is_set():
        status = _sim_status(url)
        if status and status.get("running") and status.get("t") is not None:
            samples.append((time.perf_counter(), float(status["t"])))
        stop.wait(1.0)


def _browser_executable() -> str | None:
    configured = os.environ.get("AEGIS_BROWSER_PATH")
    if configured and Path(configured).is_file():
        return configured
    candidates = [
        Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")) / "Microsoft/Edge/Application/msedge.exe",
        Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "Microsoft/Edge/Application/msedge.exe",
    ]
    return str(next((path for path in candidates if path.is_file()), "")) or None


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", type=int, required=True)
    parser.add_argument("--times", type=float, nargs="+", required=True, help="simulation times to replay")
    parser.add_argument("--camera-ids", nargs="*", help="reviewed camera IDs from cctv_cameras.json")
    parser.add_argument("--camera-limit", type=int, default=12, help="default auto-selected camera count")
    parser.add_argument("--db", type=Path, default=BACKEND / "data" / "aegis.db")
    parser.add_argument("--camera-file", type=Path, default=BACKEND / "data" / "building" / "cctv_cameras.json")
    parser.add_argument("--frames-root", type=Path, default=BACKEND / "data")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--size", choices=("960x540", "640x360", "1920x1080"), default="960x540")
    parser.add_argument("--review-shots", action="store_true", help="allow 1920x1080 reviewer images")
    parser.add_argument("--quality", type=float, default=0.86, help="JPEG quality from 0.1 through 1.0")
    parser.add_argument("--lighting", choices=("day", "artificial", "night", "all"), default="day")
    parser.add_argument("--cctv-look", action="store_true", help="store a separate scanline/vignette variant")
    parser.add_argument("--night-raw-reference", action="store_true",
                        help="also store the raw-dark render as a dark-reference variant for each night frame")
    parser.add_argument("--contact-sheet", type=Path, help="write the 12-camera x 3-lighting review sheet")
    parser.add_argument("--measure-live-sim", action="store_true", help="compare live /api/sim status rate before and during replay capture")
    parser.add_argument("--baseline-seconds", type=float, default=8.0)
    return parser.parse_args()


def main() -> int:
    args = _parse_args()
    if args.camera_limit < 5 or args.camera_limit > 134:
        raise SystemExit("--camera-limit must be between 5 and 134")
    if not 0.1 <= args.quality <= 1:
        raise SystemExit("--quality must be between 0.1 and 1.0")
    if args.size == "1920x1080" and not args.review_shots:
        raise SystemExit("1920x1080 is reserved for review shots; pass --review-shots")
    width, height = (int(value) for value in args.size.split("x"))
    data_root = args.frames_root.resolve()
    try:
        data_root.relative_to(DATA_ROOT.resolve())
    except ValueError as exc:
        raise SystemExit("--frames-root must remain inside Backend/data") from exc
    args.db = args.db.resolve()
    cameras = read_cameras(args.camera_file)
    connection = sqlite3.connect(str(args.db), timeout=30)
    connection.row_factory = sqlite3.Row
    try:
        frame_db_ready(connection)
        snapshots = {t: person_states_at(connection, args.run_id, t) for t in sorted(set(args.times))}
    finally:
        connection.close()
    selected = choose_cameras(cameras, snapshots, args)
    if not selected:
        raise SystemExit("no eligible reviewed cameras selected")
    if args.contact_sheet:
        if args.camera_ids:
            raise SystemExit("--contact-sheet uses the automatic floor-1 camera selector; omit --camera-ids")
        selected = select_camera_subset([c for c in cameras if c["id"] not in REVIEW_CAMERA_EXCLUSIONS],
                                        snapshots, limit=12, floor="floor-1")
        if len(selected) != 12:
            raise SystemExit(f"contact sheet requires 12 cameras; found {len(selected)}")
        lighting_modes = ("day", "artificial", "night")
        tasks = [(camera, float(camera.get("sample_t") or args.times[0]), light)
                 for camera in selected for light in lighting_modes]
    else:
        lighting_modes = ("day", "artificial", "night") if args.lighting == "all" else (args.lighting,)
        tasks = [(camera, t, light) for t in sorted(snapshots) for camera in selected for light in lighting_modes]

    playwright_api = None
    try:
        from playwright.sync_api import sync_playwright
        playwright_api = sync_playwright
    except ImportError as exc:
        raise SystemExit("Playwright is unavailable in this Python. Use the existing host Python with playwright installed; no install was run.") from exc

    base_samples: list[tuple[float, float]] = []
    sim_before = _sim_status(args.base_url) if args.measure_live_sim else None
    if args.measure_live_sim and sim_before and sim_before.get("running"):
        end_at = time.perf_counter() + max(1.0, args.baseline_seconds)
        while time.perf_counter() < end_at:
            status = _sim_status(args.base_url)
            if status and status.get("run_id") == sim_before.get("run_id"):
                base_samples.append((time.perf_counter(), float(status["t"])))
            time.sleep(min(1.0, max(0.0, end_at - time.perf_counter())))
    capture_samples: list[tuple[float, float]] = []
    monitor_stop = threading.Event()
    monitor = None
    if args.measure_live_sim and sim_before and sim_before.get("running"):
        monitor = threading.Thread(target=_live_monitor, args=(args.base_url, monitor_stop, capture_samples), daemon=True)
        monitor.start()

    writer = FrameWriter(args.db, data_root, limit=4); writer.start()
    frame_results = []; browser_errors = []; truth_cache: dict[tuple[int, str, float], list[dict]] = {}
    total_start = time.perf_counter()
    executable = _browser_executable()
    with playwright_api() as playwright:
        launch = {"headless": True}
        if executable:
            launch["executable_path"] = executable
            launch["args"] = ["--use-gl=angle", "--use-angle=d3d11"]
        browser = playwright.chromium.launch(**launch)
        page = browser.new_page(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
        page.on("pageerror", lambda error: browser_errors.append(f"page: {error}"))
        page.on("console", lambda message: browser_errors.append(f"console: {message.text}") if message.type == "error" else None)
        page.on("requestfailed", lambda request: browser_errors.append(f"request: {request.url}: {request.failure}"))
        try:
            page.goto(args.base_url.rstrip("/") + "/", wait_until="load", timeout=180000)
            page.wait_for_function("() => !!(window.AEGIS && typeof window.AEGIS.captureFrame === 'function')", timeout=300000)
            for camera, t, lighting in tasks:
                snapshot = {"run_id": args.run_id, "t": t, "people": snapshots[t]}
                key = (args.run_id, camera["id"], t)
                include_truth = key not in truth_cache
                options = {"width": width, "height": height, "quality": args.quality,
                           "lighting": lighting, "look": "cctv" if args.cctv_look else "clean",
                           "include_truth": include_truth}
                result = page.evaluate(
                    "async ({cameraId,snapshot,options}) => await window.AEGIS.captureFrame(cameraId,snapshot,options)",
                    {"cameraId": camera["id"], "snapshot": snapshot, "options": options},
                )
                truth = result["truth"] if include_truth else truth_cache[key]
                if include_truth:
                    truth_cache[key] = truth
                mode = "cctv-look" if args.cctv_look else "clean"
                image_path = image_relative_path(args.run_id, camera["id"], t, lighting, mode, data_root)
                writer.submit({"run_id": args.run_id, "camera_id": camera["id"], "t": t, "lighting": lighting,
                               "camera": camera, "render_mode": mode, "image_path": image_path,
                               "jpeg": base64.b64decode(result["jpeg"]), "truth": truth})
                visible_count = len(result["visible_person_ids"]) if include_truth else sum(bool(x["visible"]) for x in truth)
                frame_results.append({"camera_id": camera["id"], "name": camera.get("name"), "t": t,
                                      "lighting": lighting, "render_mode": mode, "visible_count": visible_count,
                                      "image_path": image_path, "bytes": result["bytes"],
                                      "render_ms": result["render_ms"], "encode_ms": result["encode_ms"]})
                if lighting == "night" and args.night_raw_reference:
                    raw = page.evaluate(
                        "async ({cameraId,snapshot,options}) => await window.AEGIS.captureFrame(cameraId,snapshot,options)",
                        {"cameraId": camera["id"], "snapshot": snapshot,
                         "options": {"width": width, "height": height, "quality": args.quality,
                                     "lighting": "dark", "look": "clean", "include_truth": False}},
                    )
                    ref_path = image_relative_path(args.run_id, camera["id"], t, "night", "dark-reference", data_root)
                    writer.submit({"run_id": args.run_id, "camera_id": camera["id"], "t": t, "lighting": "night",
                                   "camera": camera, "render_mode": "dark-reference", "image_path": ref_path,
                                   "jpeg": base64.b64decode(raw["jpeg"]), "truth": truth})
        finally:
            browser.close()
            try:
                writer.close()
            finally:
                if monitor:
                    monitor_stop.set(); monitor.join(timeout=5)
    elapsed = time.perf_counter() - total_start

    sheet_path = None
    if args.contact_sheet:
        from PIL import Image, ImageDraw, ImageFont
        sheet_path = args.contact_sheet.resolve(); sheet_path.parent.mkdir(parents=True, exist_ok=True)
        thumb_w, thumb_h, label_h = 320, 180, 28
        sheet = Image.new("RGB", (thumb_w * 3, (thumb_h + label_h) * 12), (18, 24, 35))
        draw = ImageDraw.Draw(sheet)
        try:
            font = ImageFont.truetype("arial.ttf", 14)
        except OSError:
            font = ImageFont.load_default()
        result_by_key = {(r["camera_id"], r["lighting"]): r for r in frame_results}
        for row, camera in enumerate(selected):
            for col, light in enumerate(("day", "artificial", "night")):
                result = result_by_key[(camera["id"], light)]
                image = Image.open(data_root / result["image_path"]).convert("RGB").resize((thumb_w, thumb_h))
                x, y = col * thumb_w, row * (thumb_h + label_h)
                sheet.paste(image, (x, y + label_h))
                draw.text((x + 6, y + 5), f"{camera['id']} · {light} · {result['visible_count']} people", fill=(240, 245, 250), font=font)
        sheet.save(sheet_path, "JPEG", quality=92, optimize=True)

    visible_counts = [result["visible_count"] for result in frame_results]
    unique_times = sorted({result["t"] for result in frame_results})
    write_samples = writer.write_ms
    report = {
        "run_id": args.run_id, "mode": "replay", "render_mode": "cctv-look" if args.cctv_look else "clean",
        "cameras": len(selected), "frames": len(frame_results), "lighting_modes": list(lighting_modes),
        "image_size": args.size, "jpeg_quality": args.quality, "frame_class_balance": frame_class_balance(visible_counts),
        "visible_people_total": sum(visible_counts), "frame_cadence_sim_seconds": [round(b - a, 3) for a, b in zip(unique_times, unique_times[1:])],
        "wall_seconds": round(elapsed, 3), "frames_per_wall_second": round(len(frame_results) / elapsed, 3) if elapsed else None,
        "render_ms_avg": round(statistics.mean(r["render_ms"] for r in frame_results), 2) if frame_results else None,
        "encode_ms_avg": round(statistics.mean(r["encode_ms"] for r in frame_results), 2) if frame_results else None,
        "writer_ms_avg": round(statistics.mean(write_samples), 2) if write_samples else None,
        "writer_ms_max": round(max(write_samples), 2) if write_samples else None,
        "queue_limit": writer.limit, "queue_peak": writer.queue_peak, "queue_dropped": 0,
        "frame_truth_rows": writer.rows_written, "disk_bytes": writer.disk_bytes,
        "contact_sheet": str(sheet_path) if sheet_path else None, "browser_errors": browser_errors,
        "live_sim_rate_before_capture": round(_rate(base_samples), 3) if base_samples else None,
        "live_sim_rate_during_capture": round(_rate(capture_samples), 3) if capture_samples else None,
        "live_run_id_measured": sim_before.get("run_id") if sim_before else None,
        "live_capture_mode": "replay-only; no live simulation state was changed",
        "frames_detail": frame_results,
    }
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
