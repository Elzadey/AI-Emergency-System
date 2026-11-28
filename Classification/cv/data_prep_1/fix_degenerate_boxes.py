"""
fix_degenerate_boxes.py

بيشيل الـ Boxes اللي عرضها أو طولها صفر (مساحتها صفر) من data/processed/fire_smoke_detection.
  - بيعدّل الـ Labels في النسخة المدمجة بس (data/raw مش بيتلمس)
  - لو صورة كل الـ Boxes بتاعتها كانت من النوع ده: الصورة + الـ Label بيتنقلوا (مش بيتمسحوا) لـ
    data/processed/fire_smoke_detection_quarantine/ بدل ما يفضلوا كـ Background غلط
  - لو الصورة من dataset_2 واتنقلت، زوجها (RGB/Thermal) بينتقل معاها عشان يفضلوا متطابقين
  - بيسجل كل سطر اتشال في reports/degenerate_boxes_fixed.txt

تشغيل من جذر المشروع:
    python cv/data_prep/fix_degenerate_boxes.py --dry-run
    python cv/data_prep/fix_degenerate_boxes.py
"""
import argparse
import shutil
from pathlib import Path

ROOT = Path("data/processed/fire_smoke_detection")
QUAR = ROOT.parent / "fire_smoke_detection_quarantine"
REPORT = Path("reports/degenerate_boxes_fixed.txt")
SPLITS = ["train", "val", "test"]


def is_valid(line):
    try:
        p = line.split()
        return len(p) == 5 and float(p[3]) > 0 and float(p[4]) > 0
    except ValueError:
        return False


def counterpart(stem):
    if stem.startswith("dataset_2_rgb__"):
        return stem.replace("dataset_2_rgb__", "dataset_2_thermal__", 1)
    if stem.startswith("dataset_2_thermal__"):
        return stem.replace("dataset_2_thermal__", "dataset_2_rgb__", 1)
    return None


def main(dry_run):
    if QUAR.exists() and any(QUAR.iterdir()) and not dry_run:
        raise SystemExit(f"{QUAR} موجود وفيه ملفات. شوفي اللي فيه الأول.")

    log, removed, rewritten = [], 0, 0
    to_move = set()                       # (split, stem)

    for sp in SPLITS:
        for lp in sorted((ROOT / "labels" / sp).glob("*.txt")):
            lines = [l for l in lp.read_text().splitlines() if l.strip()]
            good = [l for l in lines if is_valid(l)]
            if len(good) == len(lines):
                continue
            for l in lines:
                if not is_valid(l):
                    removed += 1
                    log.append(f"[{sp}] {lp.name}: {l}")
            rewritten += 1
            if good:
                if not dry_run:
                    lp.write_text("\n".join(good) + "\n")
            else:
                to_move.add((sp, lp.stem))

    # زوج RGB/Thermal ينتقلوا مع بعض
    for sp, stem in list(to_move):
        other = counterpart(stem)
        if other and (ROOT / "labels" / sp / f"{other}.txt").exists():
            to_move.add((sp, other))

    for sp, stem in sorted(to_move):
        log.append(f"[{sp}] {stem}: اتنقلت للـ quarantine (مفيش Box سليم)")
        if dry_run:
            continue
        for kind in ("images", "labels"):
            for f in (ROOT / kind / sp).glob(stem + ".*"):
                dest = QUAR / kind / sp
                dest.mkdir(parents=True, exist_ok=True)
                shutil.move(str(f), dest / f.name)

    REPORT.parent.mkdir(exist_ok=True)
    if not dry_run:
        REPORT.write_text("\n".join(log), encoding="utf-8")
    print(f"أسطر اتشالت: {removed} | ملفات Labels اتعدلت: {rewritten} | صور اتنقلت للـ quarantine: {len(to_move)}")
    print("\n".join(log))
    print("\n[DRY RUN] مفيش حاجة اتغيرت." if dry_run else f"\nتم. السجل في {REPORT}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    main(ap.parse_args().dry_run)
