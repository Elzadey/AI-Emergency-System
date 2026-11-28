"""
class_audit.py  -  READ ONLY. مبيعدّلش ولا بيحذف أي ملف.

بيعدي على كل dataset جوه data/raw/fire_smoke ويطلّع:
  - أسماء الـ Classes من الـ data.yaml
  - الـ Class IDs الفعلية الموجودة في ملفات الـ labels وعدد الـ boxes لكل واحد
  - ده لكل Split (train / val / test) ولكل Modality (rgb / thermal) لو موجودة

مكانه المقترح: cv/data_prep/class_audit.py
تشغيله من جذر المشروع:   python cv/data_prep/class_audit.py
"""
import csv
from collections import Counter, defaultdict
from pathlib import Path

try:
    import yaml
except ImportError:
    yaml = None  # pip install pyyaml

RAW = Path("data/raw/fire_smoke")
IMG_EXT = {".jpg", ".jpeg", ".png", ".bmp"}
SPLITS = {"train": "train", "val": "val", "valid": "val", "test": "test"}
MODALITIES = {"rgb", "thermal"}


def load_names(ds_dir: Path) -> dict:
    """بترجع {id: name} من data.yaml (بتدعم list و dict)."""
    for yp in ds_dir.rglob("data.yaml"):
        if yaml is None:
            return {}
        cfg = yaml.safe_load(yp.read_text(encoding="utf-8")) or {}
        names = cfg.get("names", {})
        if isinstance(names, list):
            return {i: n for i, n in enumerate(names)}
        return {int(k): v for k, v in names.items()}
    return {}


def group_of(path: Path, ds_dir: Path):
    parts = path.relative_to(ds_dir).parts
    split = next((SPLITS[p.lower()] for p in parts if p.lower() in SPLITS), "unknown")
    modality = next((p.lower() for p in parts if p.lower() in MODALITIES), "-")
    return split, modality


def audit(ds_dir: Path):
    names = load_names(ds_dir)
    images = defaultdict(int)
    labels = defaultdict(lambda: {"files": 0, "empty": 0, "bad": 0, "cls": Counter()})

    for p in ds_dir.rglob("*"):
        if not p.is_file():
            continue
        g = group_of(p, ds_dir)
        if p.suffix.lower() in IMG_EXT:
            images[g] += 1
        elif p.suffix.lower() == ".txt" and "labels" in [x.lower() for x in p.parts]:
            info = labels[g]
            info["files"] += 1
            lines = [l for l in p.read_text(errors="ignore").splitlines() if l.strip()]
            if not lines:
                info["empty"] += 1
            for ln in lines:
                try:
                    parts = ln.split()
                    cid = int(float(parts[0]))
                    vals = [float(v) for v in parts[1:5]]
                    if len(parts) < 5 or not all(0 <= v <= 1 for v in vals):
                        raise ValueError
                    info["cls"][cid] += 1
                except Exception:
                    info["bad"] += 1

    print(f"\n{'=' * 70}\n{ds_dir.name}")
    print(f"Classes في الـ yaml: {names if names else 'مش لاقي data.yaml'}")
    rows = []
    for g in sorted(set(images) | set(labels)):
        info = labels[g]
        cls_txt = ", ".join(
            f"{cid}={names.get(cid, '?')}: {n}" for cid, n in sorted(info["cls"].items())
        ) or "-"
        print(f"  [{g[0]:7s} | {g[1]:7s}] images={images[g]:6d}  label files={info['files']:6d}  "
              f"empty={info['empty']:5d}  bad={info['bad']:3d}")
        print(f"      boxes per class -> {cls_txt}")
        rows.append([ds_dir.name, g[0], g[1], images[g], info["files"], info["empty"],
                     info["bad"], cls_txt])
    return rows


def main():
    all_rows = []
    for ds in sorted(RAW.glob("dataset_*")):
        all_rows += audit(ds)

    out = Path("reports")
    out.mkdir(exist_ok=True)
    with open(out / "class_audit.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["dataset", "split", "modality", "images", "label_files",
                    "empty_labels", "bad_lines", "boxes_per_class"])
        w.writerows(all_rows)
    print("\nاتحفظ كمان في reports/class_audit.csv")


if __name__ == "__main__":
    main()
