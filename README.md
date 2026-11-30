# AEGIS – AI Emergency System

A computer-vision based emergency-awareness system. It processes videos, decides which task applies from the file name (fire & smoke, fire extinguisher, crowd, people tracking, human detection), runs the matching model, and saves an annotated video plus a JSON summary report.

## Features

- **Fire & smoke detection** – YOLOv8 detector (trained on a custom Roboflow dataset) plus a Keras image classifier (`none / smoke / fire / both`).
- **Fire extinguisher detection** – Keras classifier (`none / fire_extinguisher`).
- **Human detection** – YOLOv8n person detector plus a Keras classifier trained on 8 classes (doors open/closed, standing/lying/eating person, head, human).
- **People tracking** – YOLOv8n detections with a simple centroid tracker that assigns a stable ID per person.
- **Crowd detection & density** – YOLOv5-based crowd/head detector and a CSRNet density-map mode.
- **Evacuation scenario data** – scripts that clean and merge evacuation datasets (Pathfinder / Mendeley) into unified tables.
- **Use case** – Snowdon Towers Revit sample models and the Open BIM Suite 3D viewer.

## How `main.py` works

1. Reads every video in `video_processing/`.
2. Picks a task from the file name (checked in this order): `extinguisher` → `tracking` → `crowd` → `smoke`/`fire` → `people`/`human` (default: human detection).
3. Loads the models lazily through `ModelRegistry` (missing libraries only produce a warning).
4. Draws boxes, labels and a banner on each frame and shows it live.
5. Writes `<name>_output.mp4` to `video_processing_output/` and a `summary_report.json` (frames processed, max/avg count, elapsed time).

Live controls: `n` = skip to next video, `q` = quit.

## Project structure

```
AI-Emergency-System/
├── main.py                          # Entry point: batch video processing
├── Classification/
│   ├── classifier_models/           # Trained Keras classifiers (.keras)
│   ├── notebooks/                   # Training notebooks (human, fire&smoke, fire extinguisher)
│   └── cv/
│       ├── data_prep_1/             # Fire & smoke dataset audit / merge / fix / verify
│       ├── data_prep_2/             # Fire extinguisher dataset prep
│       ├── data_prep_3/             # Human dataset prep (8 classes, MOT -> YOLO conversion)
│       └── data_prep_4/             # Evacuation scenarios (tabular) inspect / merge / verify
├── Crowd_Detection_and-Density/     # YOLOv5-based crowd detector + CSRNet dense mode
├── Fire-and-Smoke-Detection/        # YOLOv8 training notebook, runs/, weights, sample outputs
├── Human-Detector/                  # Standalone YOLOv8n person detector (Windows only)
├── People-Tracking/                 # FairMOT training scripts + requirements
├── models/                          # Copy of the three Keras classifiers
├── use case/                        # Snowdon Towers (.rvt) + Open BIM Suite viewer
├── video_processing/                # Input videos
└── video_processing_output/         # Annotated videos + summary_report.json
```

## Folder details

| Path | What it does |
|------|--------------|
| `main.py` | Task routing, model loading, drawing, tracking, report generation |
| `Classification/classifier_models/` | `Human_Detection_classifier.keras`, `fire_extinguisher_detection_classifier.keras`, `fire_smoke_detection_classifier.keras` |
| `Classification/notebooks/` | Keras `Sequential` CNN (Conv 32/64/128 → Dense 128), 128×128 input, Adam 1e-3, class weights, EarlyStopping |
| `Classification/cv/data_prep_*` | Read-only audits, dataset merging, degenerate-box fixing, verification (each script supports `--dry-run` where relevant) |
| `Crowd_Detection_and-Density/` | `detect.py` (`--mode detection` or `--mode dense`), `train.py`, `test.py`, model configs in `models/`, dataset configs in `data/` |
| `Fire-and-Smoke-Detection/` | YOLOv8s trained for 25 epochs at 800 px; last epoch: precision ≈ 0.83, recall ≈ 0.88, mAP50 ≈ 0.857, mAP50-95 ≈ 0.459 |
| `Human-Detector/person_video.py` | YOLOv8n person detection with a counter (uses `pywin32`, Windows only) |
| `People-Tracking/` | FairMOT experiment scripts (DLA-34 / HRNet / ResNet-50, fine-tuning on MOT15/MOT20) |
| `use case/` | Revit sample building (Architectural, HVAC, Site, Structural) and the Open BIM Suite viewer (LGPL-3.0) |

## Setup

```bash
git lfs install
git clone https://github.com/Elzadey/AI-Emergency-System.git
cd AI-Emergency-System
git lfs pull          # videos, .rvt, .exe and all_dla34.pth are stored with Git LFS

pip install ultralytics opencv-python numpy tensorflow
python main.py
```

Optional for the crowd and tracking modules: `torch`, `scipy`, and the packages in `People-Tracking/requirements.txt`.

## Models used by `main.py`

| Task | Models |
|------|--------|
| Fire & smoke | `Fire-and-Smoke-Detection/runs/detect/train/weights/best.pt` (fallback `yolov8s.pt` / `yolov8n.pt`) + `fire_smoke_detection_classifier.keras` |
| Fire extinguisher | `fire_extinguisher_detection_classifier.keras` + generic YOLOv8n fallback |
| Crowd | `Crowd_Detection_and-Density/models/assets/yolo-crowd.pt` (git-ignored; fallback `Human-Detector/yolov8n.pt`) |
| People tracking | `Human-Detector/yolov8n.pt` + built-in `SimpleTracker` |
| Human detection | `Human-Detector/yolov8n.pt` + `Human_Detection_classifier.keras` |

## Known limitations

- The raw and processed datasets (`data/raw`, `data/processed`) are not in the repository, so the data-prep scripts and notebooks cannot be re-run from a fresh clone.
- `Crowd_Detection_and-Density/` imports from a `utils/` package that is not included, so its `detect.py` / `train.py` need that package added first.
- `People-Tracking/` has no `src/` folder, which the scripts in `experiments/` rely on; `all_dla34.pth` is only checked for existence by `main.py`.
- The fire extinguisher task falls back to a generic COCO YOLO model, so its detections are not extinguisher-specific and the report shows `max_count: 0`.
- The Keras classifiers are applied to the whole frame and shown as `CLASS_n` rather than class names.
- Evacuation tables produced by `data_prep_4` are not used by any model in the repo yet.

## License

No license file is included for the project itself. The Open BIM Suite viewer in `use case/` is distributed under LGPL-3.0 (see its `LICENSE`).
