"""
merge_fire_extinguisher.py

بيدمج dataset_1 + dataset_2 (طفايات الحريق) في Dataset واحدة:
    data/processed/fire_extinguisher_detection
  - Class واحد موحد: fire_extinguisher = 0
    ("fire extinguisher" و "extinguisher" بيتدمجوا في نفس الـ Class)
  - أي Class جديد غير دول بيتضاف زي ما هو بـ ID جديد (وبيتطبع تنبيه)
  - الـ Splits الأصلية محفوظة، إلا dataset_2 (مفيهاش test): الـ val بتاعها بيتقسم نصين
    (النص الأول -> val، التاني -> test). القسمة بترتيب الاسم وبتخلي نسخ الصورة الواحدة
    (نفس الاسم قبل .rf.) في نفس الجهة عشان ميحصلش تسريب بين val وtest
  - الصور المكررة (نفس الملف بالظبط) بتتشال، والـ test له الأولوية
  - Boxes اللي طالعة برا الصورة بتتقص على الحدود
  - Boxes صفرية المساحة (عرض أو طول = 0) أو الأسطر المش مفهومة بتتشال وبتتسجل
    (فمش محتاجة fix_degenerate_boxes.py بعد الدمج)
  - الصور اللي من غير Boxes (Labels فاضية) بتتحفظ كـ Background
  - مبيمسحش ولا بيعدّل أي حاجة في data/raw

تشغيل (من جذر المشروع):
    python cv/data_prep_2/merge_fire_extinguisher.py --dry-run    # عدّ بس
    python cv/data_prep_2/merge_fire_extinguisher.py              # الدمج الفعلي
"""
import argparse
import csv
import hashlib
import re
import shutil
from collections import Counter, defaultdict
from pathlib import Path

import yaml

RAW = Path("data/raw/Fire_Extinguisher")
OUT = Path("data/processed/fire_extinguisher_detection")
REPORTS = Path("reports")

UNIFIED = "fire_extinguisher"
ALIASES = {"fire extinguisher": UNIFIED, "fire_extinguisher": UNIFIED, "extinguisher": UNIFIED}

IMG_EXT = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
SPLITS = {"train": "train", "val": "val", "valid": "val", "test": "test"}
SPLIT_ORDER = ["test", "val", "train"]      # test الأول عشان لو فيه تكرار يتشال من train
RESPLIT_DS = "dataset_2"                    # لو الـ Dataset دي مفيهاش test، الـ val بتاعها بيتقسم نصين


def load_names(ds_dir):
    for yp in sorted(ds_dir.rglob("data.yaml")):
        cfg = yaml.safe_load(yp.read_text(encoding="utf-8")) or {}
        names = cfg.get("names", {})
        if isinstance(names, list):
            names = dict(enumerate(names))
        return {int(k): str(v).strip().lower() for k, v in names.items()}
    return {}


def md5(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def split_val_in_two(stems):
    """بتقسم الـ stems نصين (النص الأول val، التاني test). نسخ نفس الصورة (قبل .rf.) بتفضل مع بعض."""
    def natkey(t):
        return [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", t)]
    groups = {}
    for st in stems:
        groups.setdefault(st.split(".rf.")[0], []).append(st)
    side, count, half = {}, 0, len(stems) / 2
    for base in sorted(groups, key=natkey):
        for st in groups[base]:
            side[st] = "val" if count < half else "test"
        count += len(groups[base])
    return side


def parse_line(line, names):
    """بترجع (class_name, coords_string, clipped_bool, overflow). وبترفع ValueError لو السطر غلط."""
    parts = line.split()
    if len(parts) != 5:
        raise ValueError("expected 5 values")
    cid = int(float(parts[0]))
    cx, cy, w, h = map(float, parts[1:5])
    if cid not in names:
        raise ValueError("unknown class id")
    if min(cx, cy, w, h) < 0 or cx > 1 or cy > 1:
        raise ValueError("coordinates out of range")
    if w <= 0 or h <= 0:
        raise ValueError("degenerate box (zero width/height)")
    x1, x2, y1, y2 = cx - w / 2, cx + w / 2, cy - h / 2, cy + h / 2
    overflow = max(-x1, x2 - 1, -y1, y2 - 1)
    coords = " ".join(parts[1:5])
    clipped = False
    if overflow > 1e-6:                      # الـ Box بره الصورة: بنقصه على الحدود
        x1, x2, y1, y2 = max(0, x1), min(1, x2), max(0, y1), min(1, y2)
        if x2 - x1 < 0.002 or y2 - y1 < 0.002:
            raise ValueError("box almost entirely outside the image")
        coords = f"{(x1 + x2) / 2:.6f} {(y1 + y2) / 2:.6f} {x2 - x1:.6f} {y2 - y1:.6f}"
        clipped = True
    return names[cid], coords, clipped, overflow


def main(dry_run):
    if OUT.exists() and any(OUT.iterdir()) and not dry_run:
        raise SystemExit(f"{OUT} موجود وفيه ملفات. غيّري الاسم أو امسحيه بنفسك قبل ما تعيدي.")
    if not RAW.exists():
        raise SystemExit(f"مش لاقي {RAW.resolve()}")

    ds_dirs = sorted(p for p in RAW.glob("dataset_*") if p.is_dir())
    names_of = {d.name: load_names(d) for d in ds_dirs}
    unified = {UNIFIED: 0}
    notes = []

    # ---- نجمع الصور والـ Labels ----
    items, lbl_idx = [], {}
    for d in ds_dirs:
        lbl_idx[d.name] = {}
        for p in d.rglob("*"):
            if not p.is_file():
                continue
            rel = [x.lower() for x in p.relative_to(d).parts]
            split = next((SPLITS[x] for x in rel if x in SPLITS), "unknown")
            if p.suffix.lower() in IMG_EXT and "images" in rel:
                items.append((d.name, p, split, split))
            elif p.suffix.lower() == ".txt" and "labels" in rel:
                lbl_idx[d.name][(split, p.stem)] = p
    has_test = any(it[0] == RESPLIT_DS and it[2] == "test" for it in items)
    val_stems = sorted({it[1].stem for it in items if it[0] == RESPLIT_DS and it[2] == "val"})
    if RESPLIT_DS in lbl_idx and not has_test and val_stems:
        side = split_val_in_two(val_stems)
        items = [(ds, p, side[p.stem] if (ds == RESPLIT_DS and sp == "val") else sp, src)
                 for ds, p, sp, src in items]
        n_test = sum(1 for v in side.values() if v == "test")
        print(f"{RESPLIT_DS}: مفيهاش test، الـ val اتقسم: {len(val_stems) - n_test} val / {n_test} test")
    items.sort(key=lambda x: (SPLIT_ORDER.index(x[2]) if x[2] in SPLIT_ORDER else 9, x[0], str(x[1])))

    stats = defaultdict(Counter)
    boxes = defaultdict(Counter)
    log, seen = [], set()

    for ds, img, split, src_split in items:
        st = stats[(ds, split)]
        if split == "unknown":
            st["unknown_split"] += 1
            continue
        lbl = lbl_idx[ds].get((src_split, img.stem))
        if lbl is None:
            st["no_label_file"] += 1
            continue
        h = md5(img)
        if h in seen:
            st["duplicate"] += 1
            continue

        out_lines, bad = [], 0
        lines = [l for l in lbl.read_text(errors="ignore").splitlines() if l.strip()]
        for ln_no, ln in enumerate(lines, 1):
            try:
                cname, coords, clipped, overflow = parse_line(ln, names_of[ds])
            except Exception as e:
                bad += 1
                st["bad_lines"] += 1
                log.append(f"BAD     | {ds} | {lbl} | line {ln_no}: {ln.strip()}  ({e})")
                continue
            uname = ALIASES.get(cname, cname)
            if uname not in unified:
                unified[uname] = len(unified)
                notes.append(f"Class جديد اتضاف: {uname} -> {unified[uname]} (من {ds})")
            if clipped:
                st["boxes_clipped"] += 1
                if overflow > 1e-3:
                    log.append(f"CLIPPED | {ds} | {lbl} | line {ln_no}: {ln.strip()}")
            out_lines.append(f"{unified[uname]} {coords}")
            boxes[(ds, split)][uname] += 1

        if bad and not out_lines:            # كل الأسطر غلط: مش هنحطها Background غلط
            st["skipped_all_bad_lines"] += 1
            continue

        seen.add(h)
        st["kept"] += 1
        if not out_lines:
            st["background"] += 1
        if not dry_run:
            (OUT / "images" / split).mkdir(parents=True, exist_ok=True)
            (OUT / "labels" / split).mkdir(parents=True, exist_ok=True)
            shutil.copy2(img, OUT / "images" / split / f"{ds}__{img.name}")
            (OUT / "labels" / split / f"{ds}__{img.stem}.txt").write_text(
                "\n".join(out_lines) + ("\n" if out_lines else ""), encoding="utf-8")

    # ---- تقرير ----
    print("\n" + "=" * 86)
    rows = []
    for key in sorted(stats):
        ds, split = key
        st = stats[key]
        cls = ", ".join(f"{n}: {c}" for n, c in sorted(boxes[key].items())) or "-"
        print(f"{ds:10s} {split:6s} kept={st['kept']:5d} bg={st['background']:4d} dup={st['duplicate']:4d} "
              f"no_label={st['no_label_file']:3d} bad_lines={st['bad_lines']:3d} bad_img={st['skipped_all_bad_lines']:3d} "
              f"clip={st['boxes_clipped']:3d} | {cls}")
        rows.append([ds, split, st["kept"], st["background"], st["duplicate"], st["no_label_file"],
                     st["bad_lines"], st["skipped_all_bad_lines"], st["boxes_clipped"], cls])
    print("\nUnified classes:", unified)
    for n in notes:
        print("⚠", n)

    REPORTS.mkdir(exist_ok=True)
    with open(REPORTS / "merge_fire_extinguisher_report.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["dataset", "split", "kept", "background", "duplicates", "no_label_file",
                    "bad_lines", "skipped_bad_images", "boxes_clipped", "boxes_per_class"])
        w.writerows(rows)
    (REPORTS / "fire_extinguisher_skipped_lines.txt").write_text("\n".join(log), encoding="utf-8")
    print(f"\nreports/merge_fire_extinguisher_report.csv و reports/fire_extinguisher_skipped_lines.txt ({len(log)} سطر) اتحفظوا")

    if dry_run:
        print("\n[DRY RUN] مفيش ملفات اتكتبت.")
        return
    cfg = {"train": "images/train", "val": "images/val", "test": "images/test",
           "nc": len(unified), "names": {i: n for n, i in sorted(unified.items(), key=lambda x: x[1])}}
    (OUT / "data.yaml").write_text(yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True), encoding="utf-8")
    print(f"\nتم. الناتج في {OUT}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    main(ap.parse_args().dry_run)