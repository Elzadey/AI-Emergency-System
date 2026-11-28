"""
merge_fire_smoke.py

بيدمج الـ 3 Datasets في Dataset واحدة: data/processed/fire_smoke_detection
  - الأساس: dataset_3 (D-Fire)  ->  smoke=0, fire=1
  - الـ Classes بتتدمج بالاسم (FIRE/fire -> fire، SMOKE/smoke -> smoke)
  - الـ person بيتحذف من الـ Labels (الصور نفسها بتفضل)
  - أي Class جديد بيتضاف زي ما هو بـ ID جديد
  - الـ Thermal داخل (dataset_2/thermal) - شوفي THERMAL_KEEP تحت
  - الـ Splits الأصلية محفوظة (train/val/test)
  - الصور المكررة (نفس الملف بالظبط) بتتشال
  - مبيمسحش ولا بيعدّل أي حاجة في data/raw

تشغيل (من جذر المشروع):
    python cv/data_prep/merge_fire_smoke.py --dry-run     # عدّ بس، من غير كتابة
    python cv/data_prep/merge_fire_smoke.py               # الدمج الفعلي
"""
import argparse
import csv
import hashlib
import re
import shutil
from collections import Counter, defaultdict
from pathlib import Path

import yaml

RAW = Path("data/raw/fire_smoke")
OUT = Path("data/processed/fire_smoke_detection")
REPORTS = Path("reports")

BASE = "dataset_3"            # الأساس
DROP = {"person"}             # Classes بتتحذف من الـ Labels
# الـ Thermal: بنسيب أنهي Classes في صور الـ Thermal.
# الـ yaml بتاع RGBT-3M بيقول إن الدخان مش باين في الـ Thermal، فالـ smoke boxes
# هناك هتعلّم الموديل يدوّر على دخان مش موجود. لو عايزاها كلها: THERMAL_KEEP = None
THERMAL_KEEP = {"fire"}

IMG_EXT = {".jpg", ".jpeg", ".png", ".bmp"}
SPLITS = {"train": "train", "val": "val", "valid": "val", "test": "test"}
MODALITIES = {"rgb", "thermal"}
SPLIT_ORDER = ["test", "val", "train"]   # test الأول عشان لو فيه تكرار يتشال من train
# dataset_2 مفيهاش val: بنقسم الـ test بتاعها نصين (الأول -> val، التاني -> test)
# بلوكات متتالية حسب الاسم (مش عشوائي) عشان الـ Frames الشبه بعض ميتفرقوش، والـ RGB وصورته الحرارية بيروحوا مع بعض
RESPLIT_DS = "dataset_2"


def load_names(ds_dir):
    for yp in ds_dir.rglob("data.yaml"):
        cfg = yaml.safe_load(yp.read_text(encoding="utf-8")) or {}
        names = cfg.get("names", {})
        if isinstance(names, list):
            names = dict(enumerate(names))
        return {int(k): str(v).strip().lower() for k, v in names.items()}
    return {}


def group_of(path, ds_dir):
    parts = [p.lower() for p in path.relative_to(ds_dir).parts]
    split = next((SPLITS[p] for p in parts if p in SPLITS), "unknown")
    modality = next((p for p in parts if p in MODALITIES), "-")
    return split, modality


def label_index(ds_dir):
    idx = {}
    for p in ds_dir.rglob("*.txt"):
        if "labels" in [x.lower() for x in p.parts]:
            split, _ = group_of(p, ds_dir)
            idx[(split, p.stem)] = p
    return idx


def md5(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main(dry_run):
    if OUT.exists() and any(OUT.iterdir()) and not dry_run:
        raise SystemExit(f"{OUT} موجود وفيه ملفات. غيّري الاسم أو امسحيه بنفسك قبل ما تعيدي.")

    ds_dirs = sorted(RAW.glob("dataset_*"))
    names_of = {d.name: load_names(d) for d in ds_dirs}

    # الـ Unified Classes: نبدأ بالأساس بترتيب الـ IDs بتاعه
    unified = {n: i for i, n in sorted(names_of[BASE].items())}
    unified_note = []

    # نجمع كل الصور
    items = []
    lbl_idx = {}
    for d in ds_dirs:
        lbl_idx[d.name] = label_index(d)

    # تقسيم test بتاع dataset_2 لنصين (val / test) بالـ stem عشان RGB وThermal يفضلوا مع بعض
    ds2_side = {}
    if RESPLIT_DS in lbl_idx:
        def natkey(t):
            return [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", t)]
        stems = sorted({stem for (sp, stem) in lbl_idx[RESPLIT_DS] if sp == "test"}, key=natkey)
        half = len(stems) // 2
        ds2_side = {st: ("val" if i < half else "test") for i, st in enumerate(stems)}

    for d in ds_dirs:
        for p in d.rglob("*"):
            if p.is_file() and p.suffix.lower() in IMG_EXT:
                src_split, mod = group_of(p, d)
                split = src_split
                if d.name == RESPLIT_DS and src_split == "test":
                    split = ds2_side.get(p.stem, "test")
                items.append((d.name, p, split, mod, src_split))
    items.sort(key=lambda x: (SPLIT_ORDER.index(x[2]) if x[2] in SPLIT_ORDER else 9, x[0], str(x[1])))

    stats = defaultdict(Counter)       # (ds, mod, split) -> counters
    boxes = defaultdict(Counter)       # (ds, mod, split) -> class name -> count
    skipped_log = []
    seen_hash = {}

    for ds, img, split, mod, src_split in items:
        key = (ds, mod, split)
        st = stats[key]
        if split == "unknown":
            st["unknown_split"] += 1
            continue

        lbl = lbl_idx[ds].get((src_split, img.stem))
        if lbl is None:
            st["no_label_file"] += 1
            continue

        h = md5(img)
        if h in seen_hash:
            st["duplicate"] += 1
            continue

        names = names_of[ds]
        out_lines, bad = [], 0
        had_any = False
        for ln_no, ln in enumerate(lbl.read_text(errors="ignore").splitlines(), 1):
            if not ln.strip():
                continue
            had_any = True
            try:
                parts = ln.split()
                cid = int(float(parts[0]))
                cx, cy, w, h = [float(v) for v in parts[1:5]]
                if len(parts) != 5 or min(cx, cy, w, h) < 0 or cx > 1 or cy > 1:
                    raise ValueError
                cname = names[cid]
                coords = " ".join(parts[1:5])
                x1, x2, y1, y2 = cx - w / 2, cx + w / 2, cy - h / 2, cy + h / 2
                overflow = max(-x1, x2 - 1, -y1, y2 - 1)
                if overflow > 1e-6:
                    # الـ Box طالع بره حدود الصورة: بنقصّه على الحدود بدل ما نشيله
                    x1, x2, y1, y2 = max(0, x1), min(1, x2), max(0, y1), min(1, y2)
                    if x2 - x1 < 0.002 or y2 - y1 < 0.002:
                        raise ValueError
                    coords = f"{(x1 + x2) / 2:.6f} {(y1 + y2) / 2:.6f} {x2 - x1:.6f} {y2 - y1:.6f}"
                    st["boxes_clipped"] += 1
                    if overflow > 1e-3:
                        skipped_log.append(f"CLIPPED | {lbl} | line {ln_no}: {ln.strip()}")
            except Exception:
                bad += 1
                skipped_log.append(f"{ds} | {lbl} | line {ln_no}: {ln.strip()}")
                continue
            if cname in DROP:
                st["boxes_dropped_class"] += 1
                continue
            if mod == "thermal" and THERMAL_KEEP is not None and cname not in THERMAL_KEEP:
                st["boxes_dropped_thermal"] += 1
                continue
            if cname not in unified:
                unified[cname] = len(unified)
                unified_note.append(f"Class جديد اتضاف: {cname} -> {unified[cname]} (من {ds})")
            out_lines.append(f"{unified[cname]} {coords}")
            boxes[key][cname] += 1

        if bad and not out_lines:
            st["skipped_all_bad_lines"] += 1      # مش هنحطها كـ Background غلط
            continue

        seen_hash[h] = True
        st["kept"] += 1
        if not out_lines:
            st["kept_as_background"] += 1

        if not dry_run:
            prefix = ds if mod == "-" else f"{ds}_{mod}"
            (OUT / "images" / split).mkdir(parents=True, exist_ok=True)
            (OUT / "labels" / split).mkdir(parents=True, exist_ok=True)
            shutil.copy2(img, OUT / "images" / split / f"{prefix}__{img.name}")
            (OUT / "labels" / split / f"{prefix}__{img.stem}.txt").write_text(
                "\n".join(out_lines) + ("\n" if out_lines else ""), encoding="utf-8")

    # ---- تقرير ----
    REPORTS.mkdir(exist_ok=True)
    rows = []
    print("\n" + "=" * 78)
    for key in sorted(stats):
        ds, mod, split = key
        st = stats[key]
        cls_txt = ", ".join(f"{n}: {c}" for n, c in sorted(boxes[key].items())) or "-"
        print(f"{ds:10s} {mod:8s} {split:6s} kept={st['kept']:6d} bg={st['kept_as_background']:6d} "
              f"dup={st['duplicate']:4d} no_label={st['no_label_file']:5d} "
              f"bad_img={st['skipped_all_bad_lines']:3d} clip={st['boxes_clipped']:3d} | {cls_txt}")
        rows.append([ds, mod, split, st["kept"], st["kept_as_background"], st["duplicate"],
                     st["no_label_file"], st["skipped_all_bad_lines"],
                     st["boxes_dropped_class"], st["boxes_dropped_thermal"], cls_txt])

    print("\nUnified classes:", unified)
    for n in unified_note:
        print(n)

    with open(REPORTS / "merge_report.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["dataset", "modality", "split", "kept", "background", "duplicates",
                    "no_label_file", "skipped_bad_images", "boxes_dropped_person",
                    "boxes_dropped_thermal_smoke", "boxes_per_class"])
        w.writerows(rows)
    (REPORTS / "skipped_lines.txt").write_text("\n".join(skipped_log), encoding="utf-8")
    print(f"\nreports/merge_report.csv و reports/skipped_lines.txt ({len(skipped_log)} سطر) اتحفظوا")

    if dry_run:
        print("\n[DRY RUN] مفيش ملفات اتكتبت.")
        return

    # data.yaml جاهز للتدريب (على Colab/Kaggle غيّري path لمسار مطلق لو احتجتي)
    cfg = {
        "train": "images/train",
        "val": "images/val",
        "test": "images/test",
        "nc": len(unified),
        "names": {i: n for n, i in sorted(unified.items(), key=lambda x: x[1])},
    }
    (OUT / "data.yaml").write_text(yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True),
                                   encoding="utf-8")
    print(f"\nتم. الناتج في {OUT}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    main(ap.parse_args().dry_run)