"""
class_audit.py  -  READ ONLY (مبيعدّلش ولا بيحذف أي ملف)

بيفحص data/raw/Fire_Extinguisher (dataset_1 و dataset_2) ويطلّع لكل Dataset ولكل Split:
  - أسماء الـ Classes من data.yaml
  - عدد الصور وملفات الـ Labels والفاضي منها
  - صور من غير Labels / Labels من غير صور
  - عدد الـ Boxes لكل Class
  - الـ Annotations الغلط مقسمة حسب السبب (مع أمثلة):
        malformed      : عدد القيم مش 5 أو مش أرقام
        unknown_class  : Class ID مش موجود في data.yaml
        out_of_range   : قيمة سالبة، أو مركز الـ Box (cx/cy) برا 0..1
        degenerate     : عرض أو طول = 0
        outside_image  : Box طالع برا حدود الصورة (الدمج بيقصه على الحدود)

تشغيل من جذر المشروع:   python cv/data_prep_2/class_audit.py
الناتج: reports/fire_extinguisher_class_audit.csv
"""
import csv
from collections import Counter, defaultdict
from pathlib import Path

import yaml

RAW = Path("data/raw/Fire_Extinguisher")
REPORTS = Path("reports")
IMG_EXT = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
SPLITS = {"train": "train", "val": "val", "valid": "val", "test": "test"}
REASONS = ["malformed", "unknown_class", "out_of_range", "degenerate", "outside_image"]


def load_names(ds_dir):
    for yp in sorted(ds_dir.rglob("data.yaml")):
        cfg = yaml.safe_load(yp.read_text(encoding="utf-8")) or {}
        names = cfg.get("names", {})
        if isinstance(names, list):
            names = dict(enumerate(names))
        print(f"YAML: {yp}")
        return {int(k): str(v).strip() for k, v in names.items()}
    print(f"WARNING: مفيش data.yaml في {ds_dir}")
    return {}


def check_line(line, names):
    """بترجع (class_id, None) لو السطر سليم، أو (None, reason) لو غلط."""
    parts = line.split()
    try:
        if len(parts) != 5:
            return None, "malformed"
        cid = int(float(parts[0]))
        cx, cy, w, h = map(float, parts[1:5])
    except ValueError:
        return None, "malformed"
    if cid not in names:
        return None, "unknown_class"
    if min(cx, cy, w, h) < 0 or cx > 1 or cy > 1:          # نفس تعريف سكربت الدمج
        return None, "out_of_range"
    if w <= 0 or h <= 0:
        return None, "degenerate"
    if cx - w / 2 < -1e-6 or cx + w / 2 > 1 + 1e-6 or cy - h / 2 < -1e-6 or cy + h / 2 > 1 + 1e-6:
        return None, "outside_image"
    return cid, None


def audit_dataset(ds_dir):
    print("\n" + "=" * 80 + f"\nDATASET: {ds_dir.name}\n" + "=" * 80)
    names = load_names(ds_dir)
    print("Classes:", names)

    image_stems = defaultdict(set)
    label_stems = defaultdict(set)
    info = defaultdict(lambda: {"empty": 0, "boxes": Counter(), "reasons": Counter(), "examples": defaultdict(list)})

    for p in ds_dir.rglob("*"):
        if not p.is_file():
            continue
        rel = [x.lower() for x in p.relative_to(ds_dir).parts]
        split = next((SPLITS[x] for x in rel if x in SPLITS), "unknown")
        if split == "unknown":
            continue
        if p.suffix.lower() in IMG_EXT and "images" in rel:
            image_stems[split].add(p.stem)
        elif p.suffix.lower() == ".txt" and "labels" in rel:
            label_stems[split].add(p.stem)
            d = info[split]
            lines = [l.strip() for l in p.read_text(encoding="utf-8", errors="ignore").splitlines() if l.strip()]
            d["empty"] += not lines
            for n, ln in enumerate(lines, 1):
                cid, reason = check_line(ln, names)
                if reason:
                    d["reasons"][reason] += 1
                    if len(d["examples"][reason]) < 3:
                        d["examples"][reason].append(f"{p.name} line {n}: {ln}")
                else:
                    d["boxes"][cid] += 1

    rows = []
    for split in ["train", "val", "test", "unknown"]:
        d = info[split]
        no_lbl = sorted(image_stems[split] - label_stems[split])
        no_img = sorted(label_stems[split] - image_stems[split])
        invalid = sum(d["reasons"].values())
        boxes_txt = ", ".join(f"{c}={names.get(c, '?')}: {n}" for c, n in sorted(d["boxes"].items())) or "-"

        print(f"\n[{split.upper()}]")
        print(f"Images: {len(image_stems[split])} | Label files: {len(label_stems[split])} | Empty labels: {d['empty']}")
        print(f"Images without labels: {len(no_lbl)} | Labels without images: {len(no_img)}")
        print(f"Valid boxes: {boxes_txt}")
        print(f"Invalid annotations: {invalid}" + (f"  {dict(d['reasons'])}" if invalid else ""))
        for reason, exs in d["examples"].items():
            for e in exs:
                print(f"    [{reason}] {e}")
        if no_lbl:
            print("Missing label examples:", no_lbl[:5])
        if no_img:
            print("Missing image examples:", no_img[:5])

        base = [ds_dir.name, split]
        tail = [len(image_stems[split]), len(label_stems[split]), d["empty"], invalid, len(no_lbl), len(no_img)]
        reasons = [d["reasons"][r] for r in REASONS]
        if d["boxes"]:
            for cid, n in sorted(d["boxes"].items()):
                rows.append(base + [cid, names.get(cid, "UNKNOWN"), n] + tail + reasons)
        else:
            rows.append(base + ["", "", 0] + tail + reasons)
    return rows


def main():
    if not RAW.exists():
        raise SystemExit(f"Dataset directory not found: {RAW.resolve()}")
    datasets = sorted(p for p in RAW.glob("dataset_*") if p.is_dir())
    if not datasets:
        raise SystemExit(f"No dataset_* folders found inside {RAW}")

    print("\nFIRE EXTINGUISHER DATA AUDIT")
    print(f"Raw directory: {RAW.resolve()} | Datasets found: {len(datasets)}")
    all_rows = []
    for ds in datasets:
        all_rows += audit_dataset(ds)

    REPORTS.mkdir(parents=True, exist_ok=True)
    out = REPORTS / "fire_extinguisher_class_audit.csv"
    with open(out, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["dataset", "split", "class_id", "class_name", "bounding_boxes", "images", "label_files",
                    "empty_labels", "invalid_annotations", "images_without_labels", "labels_without_images"] + REASONS)
        w.writerows(all_rows)
    print(f"\nAUDIT COMPLETED. Report saved: {out.resolve()}\nREAD ONLY: No original files were modified.")


if __name__ == "__main__":
    main()