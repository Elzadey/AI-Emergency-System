import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np


# ── إعداد المسارات الأساسية لمشروع AEGIS ─────────────────────────────────────────
BASE_DIR = Path(__file__).resolve().parent
INPUT_VIDEOS_DIR = BASE_DIR / "video_processing"
OUTPUT_VIDEOS_DIR = BASE_DIR / "video_processing_output"

VIDEO_EXTENSIONS = {".mp4", ".avi", ".mov", ".mkv", ".3gp", ".wmv", ".webm"}


def normalize_video_key(stem: str) -> str:
    """توحيد اسم الفيديو (بدون أرقام نهائية ومسافات زائدة) لتحديد النوع بسهولة."""
    cleaned = stem.lower().strip().replace("_", " ").replace("-", " ")
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned


def detect_task_from_filename(filename: str) -> str:
    """تحديد المهمة المناسبة بناءً على اسم ملف الفيديو."""
    key = normalize_video_key(Path(filename).stem)

    if "fire extinguisher" in key or "extinguisher" in key:
        return "fire_extinguisher"
    if "people tracking" in key or "tracking" in key:
        return "people_tracking"
    if "crowd" in key:
        return "crowd"
    if "smoke" in key or "fire" in key:
        return "fire_smoke"
    if "people" in key or "human" in key or "person" in key:
        return "human_detection"

    return "human_detection"


# ── محمّل الموديلات مع Fallback آمن ─────────────────────────────────────────────
class ModelRegistry:
    """تحميل الموديلات المتاحة عند الحاجة مع معالجة أي نقص في المكتبات."""

    def __init__(self, base_dir: Path) -> None:
        self.base_dir = base_dir
        self._cache: Dict[str, Any] = {}
        self._keras_mod = None
        self._yolo_cls = None
        self._torch_mod = None

    def _get_ultralytics_yolo(self):
        if self._yolo_cls is None:
            try:
                from ultralytics import YOLO
                self._yolo_cls = YOLO
            except Exception as exc:
                print(f"[WARN] Ultralytics غير متاح: {exc}")
                self._yolo_cls = False
        return self._yolo_cls if self._yolo_cls else None

    def _get_keras(self):
        if self._keras_mod is None:
            try:
                import keras
                self._keras_mod = keras
            except Exception:
                try:
                    from tensorflow import keras
                    self._keras_mod = keras
                except Exception as exc:
                    print(f"[WARN] Keras/TensorFlow غير متاح: {exc}")
                    self._keras_mod = False
        return self._keras_mod if self._keras_mod else None

    def _get_torch(self):
        if self._torch_mod is None:
            try:
                import torch
                self._torch_mod = torch
            except Exception as exc:
                print(f"[WARN] PyTorch غير متاح: {exc}")
                self._torch_mod = False
        return self._torch_mod if self._torch_mod else None

    def load_yolo_model(self, cache_key: str, candidate_paths: List[Path]):
        if cache_key in self._cache:
            return self._cache[cache_key]

        YOLO = self._get_ultralytics_yolo()
        if YOLO is None:
            self._cache[cache_key] = None
            return None

        for path in candidate_paths:
            if path.exists():
                try:
                    print(f"[INFO] تحميل موديل YOLO من: {path}")
                    model = YOLO(str(path))
                    self._cache[cache_key] = model
                    return model
                except Exception as exc:
                    print(f"[WARN] فشل تحميل {path}: {exc}")

        self._cache[cache_key] = None
        return None

    def load_keras_classifier(self, cache_key: str, model_path: Path):
        if cache_key in self._cache:
            return self._cache[cache_key]

        keras = self._get_keras()
        if keras is None or not model_path.exists():
            self._cache[cache_key] = None
            return None

        try:
            print(f"[INFO] تحميل مصنف Keras من: {model_path}")
            model = keras.models.load_model(str(model_path), compile=False)
            self._cache[cache_key] = model
            return model
        except Exception as exc:
            print(f"[WARN] تعذر تحميل {model_path}: {exc}")
            self._cache[cache_key] = None
            return None

    def check_dla34_weight(self) -> Optional[Path]:
        weight_path = self.base_dir / "People-Tracking" / "models" / "weights" / "all_dla34.pth"
        return weight_path if weight_path.exists() else None


# ── متتبع بسيط للأشخاص عبر الإطارات (Centroid / IoU Fallback) ─────────────────
class SimpleTracker:
    """تتبع بسيط يربط صناديق الأشخاص بين الإطارات ويعطي كل شخص ID ثابتًا."""

    def __init__(self, max_lost: int = 15, max_dist: float = 90.0) -> None:
        self.next_id = 1
        self.tracks: Dict[int, Dict[str, Any]] = {}
        self.max_lost = max_lost
        self.max_dist = max_dist

    @staticmethod
    def _center(box: Tuple[int, int, int, int]) -> Tuple[float, float]:
        x1, y1, x2, y2 = box
        return ((x1 + x2) / 2.0, (y1 + y2) / 2.0)

    def update(self, boxes: List[Tuple[int, int, int, int]]) -> List[Tuple[int, Tuple[int, int, int, int]]]:
        centers = [self._center(b) for b in boxes]
        assigned: List[Tuple[int, Tuple[int, int, int, int]]] = []
        used_track_ids = set()

        for box, ctr in zip(boxes, centers):
            best_id = None
            best_dist = self.max_dist

            for tid, tr in self.tracks.items():
                if tid in used_track_ids:
                    continue
                t_ctr = tr["center"]
                dist = float(np.hypot(ctr[0] - t_ctr[0], ctr[1] - t_ctr[1]))
                if dist < best_dist:
                    best_dist = dist
                    best_id = tid

            if best_id is not None:
                self.tracks[best_id]["center"] = ctr
                self.tracks[best_id]["lost"] = 0
                used_track_ids.add(best_id)
                assigned.append((best_id, box))
            else:
                tid = self.next_id
                self.next_id += 1
                self.tracks[tid] = {"center": ctr, "lost": 0}
                used_track_ids.add(tid)
                assigned.append((tid, box))

        to_delete = []
        for tid, tr in self.tracks.items():
            if tid not in used_track_ids:
                tr["lost"] += 1
                if tr["lost"] > self.max_lost:
                    to_delete.append(tid)

        for tid in to_delete:
            del self.tracks[tid]

        return assigned


# ── دوال الرسم والمعالجة حسب نوع الفيديو ────────────────────────────────────────
def draw_banner(frame: np.ndarray, text: str, bg_color: Tuple[int, int, int] = (30, 64, 175)) -> None:
    cv2.rectangle(frame, (0, 0), (min(frame.shape[1], 680), 42), bg_color, -1)
    cv2.putText(
        frame,
        text,
        (12, 27),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.65,
        (255, 255, 255),
        2,
        cv2.LINE_AA,
    )


def run_keras_classification_overlay(frame: np.ndarray, keras_model: Any, label_prefix: str) -> str:
    """تشغيل مصنف .keras على الإطار وإرجاع نص الحالة."""
    try:
        input_shape = keras_model.input_shape
        if isinstance(input_shape, list):
            input_shape = input_shape[0]
        h = input_shape[1] if len(input_shape) >= 4 and input_shape[1] else 224
        w = input_shape[2] if len(input_shape) >= 4 and input_shape[2] else 224

        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        resized = cv2.resize(rgb, (w, h)).astype("float32") / 255.0
        batch = np.expand_dims(resized, axis=0)

        preds = keras_model.predict(batch, verbose=0)
        probs = np.array(preds).squeeze()

        if probs.ndim == 0 or probs.size == 1:
            score = float(probs)
            state = "POSITIVE" if score >= 0.5 else "NEGATIVE"
            conf = score if score >= 0.5 else (1.0 - score)
        else:
            idx = int(np.argmax(probs))
            conf = float(probs[idx])
            state = f"CLASS_{idx}"

        text = f"{label_prefix}: {state} ({conf:.2f})"
        cv2.putText(
            frame,
            text,
            (12, 72),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.65,
            (0, 255, 255),
            2,
            cv2.LINE_AA,
        )
        return f"{state} ({conf:.2f})"
    except Exception:
        return "N/A"


def process_frame(
    frame: np.ndarray,
    task: str,
    registry: ModelRegistry,
    tracker: SimpleTracker,
) -> Tuple[np.ndarray, Dict[str, Any]]:
    """معالجة إطار واحد حسب المهمة المحددة."""
    stats: Dict[str, Any] = {"detected_count": 0, "tracked_ids": 0}
    annotated = frame.copy()

    if task == "fire_smoke":
        yolo_model = registry.load_yolo_model(
            "fire_smoke_yolo",
            [
                BASE_DIR / "Fire-and-Smoke-Detection" / "runs" / "detect" / "train" / "weights" / "best.pt",
                BASE_DIR / "Fire-and-Smoke-Detection" / "yolov8s.pt",
                BASE_DIR / "Fire-and-Smoke-Detection" / "yolov8n.pt",
            ],
        )
        keras_cls = registry.load_keras_classifier(
            "fire_smoke_keras",
            BASE_DIR / "Classification" / "classifier_models" / "fire_smoke_detection_classifier.keras",
        )

        count = 0
        if yolo_model is not None:
            results = yolo_model(annotated, conf=0.35, verbose=False)
            for r in results:
                for box in r.boxes:
                    count += 1
                    x1, y1, x2, y2 = map(int, box.xyxy[0])
                    cls_id = int(box.cls[0])
                    conf = float(box.conf[0])
                    cls_name = r.names.get(cls_id, str(cls_id)) if hasattr(r, "names") else str(cls_id)
                    cv2.rectangle(annotated, (x1, y1), (x2, y2), (0, 69, 255), 2)
                    cv2.putText(
                        annotated,
                        f"{cls_name} {conf:.2f}",
                        (x1, max(20, y1 - 8)),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.55,
                        (0, 215, 255),
                        2,
                    )
        if keras_cls is not None:
            run_keras_classification_overlay(annotated, keras_cls, "Classifier")

        stats["detected_count"] = count
        draw_banner(annotated, f"Task: Fire & Smoke | Detections: {count}", (185, 28, 28))

    elif task == "fire_extinguisher":
        keras_cls = registry.load_keras_classifier(
            "fire_ext_keras",
            BASE_DIR / "Classification" / "classifier_models" / "fire_extinguisher_detection_classifier.keras",
        )
        yolo_fallback = registry.load_yolo_model(
            "generic_yolo",
            [
                BASE_DIR / "Human-Detector" / "yolov8n.pt",
                BASE_DIR / "Fire-and-Smoke-Detection" / "yolov8n.pt",
            ],
        )
        cls_info = "N/A"
        if keras_cls is not None:
            cls_info = run_keras_classification_overlay(annotated, keras_cls, "Extinguisher CLS")
        if yolo_fallback is not None:
            results = yolo_fallback(annotated, conf=0.4, verbose=False)
            for r in results:
                for box in r.boxes:
                    x1, y1, x2, y2 = map(int, box.xyxy[0])
                    cv2.rectangle(annotated, (x1, y1), (x2, y2), (234, 88, 12), 2)

        stats["classifier_result"] = cls_info
        draw_banner(annotated, f"Task: Fire Extinguisher | {cls_info}", (194, 65, 12))

    elif task == "crowd":
        crowd_model = registry.load_yolo_model(
            "crowd_yolo",
            [
                BASE_DIR / "Crowd_Detection_and-Density" / "models" / "assets" / "yolo-crowd.pt",
                BASE_DIR / "Crowd_Detection_and-Density" / "models" / "assets" / "yolov5s.pt",
                BASE_DIR / "Human-Detector" / "yolov8n.pt",
            ],
        )
        count = 0
        if crowd_model is not None:
            results = crowd_model(annotated, conf=0.35, verbose=False)
            for r in results:
                for box in r.boxes:
                    count += 1
                    x1, y1, x2, y2 = map(int, box.xyxy[0])
                    conf = float(box.conf[0])
                    cv2.rectangle(annotated, (x1, y1), (x2, y2), (16, 185, 129), 2)
                    cv2.putText(
                        annotated,
                        f"Crowd {conf:.2f}",
                        (x1, max(20, y1 - 8)),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.5,
                        (16, 185, 129),
                        1,
                    )

        stats["detected_count"] = count
        draw_banner(annotated, f"Task: Crowd Detection | Count: {count}", (4, 120, 87))

    elif task == "people_tracking":
        dla_weight = registry.check_dla34_weight()
        tracker_mode = "JDE-Fallback(YOLOv8+ID)"
        if dla_weight is not None:
            tracker_mode = f"Tracker-ID ({dla_weight.name} available)"

        person_model = registry.load_yolo_model(
            "person_yolo",
            [
                BASE_DIR / "Human-Detector" / "yolov8n.pt",
                BASE_DIR / "Fire-and-Smoke-Detection" / "yolov8n.pt",
            ],
        )
        person_boxes: List[Tuple[int, int, int, int]] = []
        if person_model is not None:
            results = person_model(annotated, conf=0.4, verbose=False)
            for r in results:
                for box in r.boxes:
                    cls_id = int(box.cls[0])
                    if cls_id == 0:  # person class
                        x1, y1, x2, y2 = map(int, box.xyxy[0])
                        person_boxes.append((x1, y1, x2, y2))

        tracked_items = tracker.update(person_boxes)
        for tid, (x1, y1, x2, y2) in tracked_items:
            cv2.rectangle(annotated, (x1, y1), (x2, y2), (217, 70, 239), 2)
            cv2.putText(
                annotated,
                f"ID #{tid}",
                (x1, max(20, y1 - 8)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.6,
                (217, 70, 239),
                2,
            )

        stats["detected_count"] = len(person_boxes)
        stats["tracked_ids"] = len(tracked_items)
        draw_banner(
            annotated,
            f"Task: People Tracking | Active IDs: {len(tracked_items)} | {tracker_mode}",
            (126, 34, 206),
        )

    else:  # human_detection
        person_model = registry.load_yolo_model(
            "person_yolo",
            [
                BASE_DIR / "Human-Detector" / "yolov8n.pt",
                BASE_DIR / "Fire-and-Smoke-Detection" / "yolov8n.pt",
            ],
        )
        keras_cls = registry.load_keras_classifier(
            "human_keras",
            BASE_DIR / "Classification" / "classifier_models" / "Human_Detection_classifier.keras",
        )
        count = 0
        if person_model is not None:
            results = person_model(annotated, conf=0.45, verbose=False)
            for r in results:
                for box in r.boxes:
                    cls_id = int(box.cls[0])
                    conf = float(box.conf[0])
                    if cls_id == 0:
                        count += 1
                        x1, y1, x2, y2 = map(int, box.xyxy[0])
                        cv2.rectangle(annotated, (x1, y1), (x2, y2), (37, 99, 235), 2)
                        cv2.putText(
                            annotated,
                            f"Person {count} ({conf:.2f})",
                            (x1, max(20, y1 - 8)),
                            cv2.FONT_HERSHEY_SIMPLEX,
                            0.55,
                            (37, 99, 235),
                            2,
                        )
        if keras_cls is not None:
            run_keras_classification_overlay(annotated, keras_cls, "Human CLS")

        stats["detected_count"] = count
        draw_banner(annotated, f"Task: Human Detection | Persons: {count}", (29, 78, 216))

    return annotated, stats


# ── حلقة المعالجة اللايف وحفظ الفيديوهات ────────────────────────────────────────
def process_all_videos(input_dir: Path, output_dir: Path) -> None:
    if not input_dir.exists():
        print(f"[ERROR] مجلد الفيديوهات غير موجود: {input_dir}")
        return

    video_files = sorted(
        [p for p in input_dir.iterdir() if p.is_file() and p.suffix.lower() in VIDEO_EXTENSIONS],
        key=lambda p: p.name.lower(),
    )

    if not video_files:
        print(f"[INFO] لم يتم العثور على أي ملفات فيديو داخل: {input_dir}")
        return

    output_dir.mkdir(parents=True, exist_ok=True)
    registry = ModelRegistry(BASE_DIR)

    print(f"[INFO] تم العثور على {len(video_files)} فيديو في: {input_dir}")
    print(f"[INFO] سيتم حفظ النتائج في: {output_dir}")
    print("[INFO] أثناء العرض اللايف: اضغطي 'n' لتخطي الفيديو الحالي، أو 'q' للخروج.")

    window_name = "AEGIS Live Video Processing"
    cv2.namedWindow(window_name, cv2.WINDOW_NORMAL)

    summary_records: List[Dict[str, Any]] = []
    stop_all = False

    for idx, video_path in enumerate(video_files, start=1):
        if stop_all:
            break

        task = detect_task_from_filename(video_path.name)
        out_file_path = output_dir / f"{video_path.stem}_output.mp4"

        cap = cv2.VideoCapture(str(video_path))
        if not cap.isOpened():
            print(f"[WARN] تعذر فتح الفيديو: {video_path.name}")
            summary_records.append({
                "video": video_path.name,
                "task": task,
                "status": "failed_to_open",
            })
            continue

        fps = cap.get(cv2.CAP_PROP_FPS)
        if not fps or fps <= 1.0 or fps > 120.0:
            fps = 25.0

        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))

        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        writer = cv2.VideoWriter(str(out_file_path), fourcc, fps, (width, height))

        tracker = SimpleTracker()
        frame_idx = 0
        max_count = 0
        sum_count = 0
        start_time = time.time()

        print(f"\n[{idx}/{len(video_files)}] تشغيل: {video_path.name}  -->  المهمة: {task}")

        while True:
            ret, frame = cap.read()
            if not ret:
                break

            frame_idx += 1
            annotated, frame_stats = process_frame(frame, task, registry, tracker)
            writer.write(annotated)

            det_cnt = int(frame_stats.get("detected_count", 0))
            max_count = max(max_count, det_cnt)
            sum_count += det_cnt

            # تصغير نافذة العرض إذا كانت الدقة كبيرة جدًا لتسهيل المتابعة
            display_frame = annotated
            if display_frame.shape[1] > 1280:
                scale = 1280.0 / display_frame.shape[1]
                display_frame = cv2.resize(
                    display_frame,
                    (1280, int(display_frame.shape[0] * scale)),
                )

            cv2.imshow(window_name, display_frame)
            key = cv2.waitKey(1) & 0xFF

            if key == ord("q"):
                print("[INFO] تم إيقاف التشغيل بناءً على طلب المستخدم (q).")
                stop_all = True
                break
            elif key == ord("n"):
                print(f"[INFO] تم الانتقال للفيديو التالي (n) بعد معالجة {frame_idx} إطار.")
                break

        cap.release()
        writer.release()

        elapsed = round(time.time() - start_time, 2)
        avg_count = round(sum_count / max(frame_idx, 1), 2)

        print(
            f"[SAVED] {out_file_path.name} | Frames: {frame_idx}/{total_frames} | "
            f"Max: {max_count} | Avg: {avg_count} | Time: {elapsed}s"
        )

        summary_records.append({
            "video": video_path.name,
            "output_video": out_file_path.name,
            "task": task,
            "frames_processed": frame_idx,
            "total_frames": total_frames,
            "max_count": max_count,
            "avg_count": avg_count,
            "elapsed_sec": elapsed,
        })

    cv2.destroyAllWindows()

    report_path = output_dir / "summary_report.json"
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(summary_records, f, ensure_ascii=False, indent=2)

    print(f"\n[DONE] انتهت المعالجة. تم حفظ التقرير في: {report_path}")


if __name__ == "__main__":
    process_all_videos(INPUT_VIDEOS_DIR, OUTPUT_VIDEOS_DIR)