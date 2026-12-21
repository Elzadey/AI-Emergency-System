"""Persistent, local YOLO worker for rendered AEGIS camera frames."""
from __future__ import annotations

import base64
import json
import sys

import cv2
import numpy as np
from ultralytics import YOLO

ROOT = __import__("pathlib").Path(__file__).resolve().parents[2]
PERSON_MODEL = ROOT / "Human-Detector" / "yolov8n.pt"
FIRE_MODEL = ROOT / "Fire-and-Smoke-Detection" / "runs" / "detect" / "train" / "weights" / "best.pt"
HAZARD_CONFIDENCE = 0.32


def emit(value):
    sys.stdout.write(json.dumps(value, separators=(",", ":")) + "\n")
    sys.stdout.flush()


def main():
    person_model = YOLO(str(PERSON_MODEL))
    fire_model = YOLO(str(FIRE_MODEL))
    emit({"type": "ready", "person_model": PERSON_MODEL.name, "fire_model": FIRE_MODEL.name})
    for line in sys.stdin:
        try:
            request = json.loads(line)
            raw = base64.b64decode(request["jpeg"], validate=True)
            image = cv2.imdecode(np.frombuffer(raw, dtype=np.uint8), cv2.IMREAD_COLOR)
            if image is None:
                raise ValueError("camera frame was not a decodable image")
            height, width = image.shape[:2]
            detections = []
            for model, allowed, threshold, image_size in ((person_model, {"person"}, 0.25, 640),
                                                            (fire_model, {"fire", "smoke"}, 0.32, 320)):
                result = model.predict(image, imgsz=image_size, conf=threshold, max_det=100, verbose=False)[0]
                for box in result.boxes:
                    class_id = int(box.cls.item())
                    label = str(model.names[class_id]).lower()
                    if label not in allowed:
                        continue
                    x1, y1, x2, y2 = (float(v) for v in box.xyxy[0].tolist())
                    confidence = float(box.conf.item())
                    detections.append({"label": label, "confidence": round(confidence, 3),
                                       "box": [round(x1, 1), round(y1, 1), round(x2, 1), round(y2, 1)]})
            emit({"type": "result", "request_id": request.get("request_id"), "width": width,
                  "height": height, "detections": detections,
                  "fire": any(d["label"] == "fire" and d["confidence"] >= HAZARD_CONFIDENCE for d in detections),
                  "smoke": any(d["label"] == "smoke" and d["confidence"] >= HAZARD_CONFIDENCE for d in detections)})
        except Exception as exc:  # Keep the worker alive for the next camera frame.
            emit({"type": "error", "request_id": request.get("request_id") if "request" in locals() else None,
                  "message": str(exc)})


if __name__ == "__main__":
    main()
