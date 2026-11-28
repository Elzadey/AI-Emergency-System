"""
rebalance_lying.py

الـ test مفيهوش ولا صورة lying_person، فمش هنقدر نقيس أداء الـ Class ده.
السكريبت بينقل جزء من صور lying_person من الـ train للـ test (بيشتغل بعد merge_human.py):

  - بيدور على الصور اللي فيها lying_person في data/processed/human_detection/images/train
  - نسخ نفس الصورة الأصلية (نفس الاسم قبل .rf.) بتتنقل كلها مع بعض، عشان ميحصلش تسريب
    (نسخة في الـ train ونسخة تانية من نفس الصورة في الـ test)
  - بينقل (مش بيمسح): الصورة + الـ Label بتاعها
  - الـ val مبيتلمسش (فيه lying_person أصلًا)
  - بيسجل اللي اتنقل في reports/lying_rebalance_moved.txt

تشغيل من جذر المشروع:
    python cv/data_prep_3/rebalance_lying.py --dry-run
    python cv/data_prep_3/rebalance_lying.py                 # ينقل 15% من صور lying_person للـ test
    python cv/data_prep_3/rebalance_lying.py --frac 0.2      # نسبة تانية
بعدها شغّلي verify_human.py
"""
import argparse
import math
import random
import re
import shutil
from collections import defaultdict
from pathlib import Path

import yaml

ROOT = Path("data/processed/human_detection")
REPORT = Path("reports/lying_rebalance_moved.txt")
CLASS_NAME = "lying_person"
SEED = 42


def natkey(t):
    return [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", t)]


def count_split(sp, cid):
    imgs = boxes = 0
    for lp in (ROOT / "labels" / sp).glob("*.txt"):
        n = sum(1 for l in lp.read_text(encoding="utf-8").splitlines() if l.split() and int(l.split()[0]) == cid)
        imgs += n > 0
        boxes += n
    return imgs, boxes


def main(frac, dry_run):
    cfg = yaml.safe_load((ROOT / "data.yaml").read_text(encoding="utf-8"))
    names = {int(k): v for k, v in cfg["names"].items()}
    cid = next((k for k, v in names.items() if v == CLASS_NAME), None)
    if cid is None:
        raise SystemExit(f"مفيش Class اسمه {CLASS_NAME} في data.yaml: {names}")

    print(f"{CLASS_NAME} = ID {cid}. قبل النقل (صور / Boxes):")
    for sp in ["train", "val", "test"]:
        print(f"   {sp:5s} {count_split(sp, cid)}")

    # الصور اللي فيها lying في الـ train، متجمعة حسب الصورة الأصلية
    groups = defaultdict(list)
    n_lying_imgs = 0
    for sp in ["train", "val", "test"]:
        n_lying_imgs += count_split(sp, cid)[0]
    for lp in sorted((ROOT / "labels" / "train").glob("*.txt"), key=lambda p: natkey(p.stem)):
        if any(l.split() and int(l.split()[0]) == cid for l in lp.read_text(encoding="utf-8").splitlines()):
            groups[lp.stem.split(".rf.")[0]].append(lp.stem)
    if not groups:
        raise SystemExit("مفيش صور lying_person في الـ train.")

    # نسخ نفس الصورة اللي فيها أي Label من النوع ده بتتنقل كلها، حتى لو نسخة منها مفيهاش lying
    all_train = defaultdict(list)
    for lp in (ROOT / "labels" / "train").glob("*.txt"):
        all_train[lp.stem.split(".rf.")[0]].append(lp.stem)

    target = max(1, math.ceil(n_lying_imgs * frac))
    bases = sorted(groups, key=natkey)
    random.Random(SEED).shuffle(bases)
    chosen, moved_lying = [], 0
    for b in bases:
        if moved_lying >= target:
            break
        chosen.append(b)
        moved_lying += len(groups[b])
    stems = sorted({st for b in chosen for st in all_train[b]}, key=natkey)

    print(f"\nهنقل {len(chosen)} صورة أصلية ({len(stems)} ملف، منهم {moved_lying} فيهم {CLASS_NAME}) من train لـ test "
          f"(المطلوب ~{target} صورة = {frac:.0%} من كل صور {CLASS_NAME})")
    if dry_run:
        print("\n[DRY RUN] مفيش حاجة اتنقلت.")
        return

    log = []
    for st in stems:
        for kind in ("images", "labels"):
            for f in (ROOT / kind / "train").glob(st + ".*"):
                dest = ROOT / kind / "test"
                dest.mkdir(parents=True, exist_ok=True)
                shutil.move(str(f), dest / f.name)
                log.append(f"{kind}/train/{f.name} -> {kind}/test/")
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text("\n".join(log), encoding="utf-8")

    print("\nبعد النقل (صور / Boxes):")
    for sp in ["train", "val", "test"]:
        print(f"   {sp:5s} {count_split(sp, cid)}")
    print(f"\nتم. السجل في {REPORT}. شغّلي verify_human.py دلوقتي.")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--frac", type=float, default=0.15, help="نسبة صور lying_person اللي تتنقل للـ test")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    main(a.frac, a.dry_run)
