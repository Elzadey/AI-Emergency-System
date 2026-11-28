"""
verify_human.py  -  READ ONLY

بيفحص data/processed/human_detection بعد الدمج:
  - كل صورة ليها Label والعكس
  - كل Class ID موجود في data.yaml
  - كل القيم بين 0 و 1 والـ Box مساحته أكبر من صفر وجوه حدود الصورة
  - كل صورة بتتفتح (مش تالفة)
  - مفيش Split فاضي (بيطبع تنبيه لو test فاضي)

تشغيل من جذر المشروع:   python cv/data_prep_3/verify_human.py
"""
from collections import Counter
from pathlib import Path

import yaml
from PIL import Image

ROOT = Path("data/processed/human_detection")
IMG_EXT = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
SPLITS = ["train", "val", "test"]


def main():
    problems = []
    cfg = yaml.safe_load((ROOT / "data.yaml").read_text(encoding="utf-8"))
    names = {int(k): v for k, v in cfg["names"].items()}
    print("classes:", names)
    total = Counter()

    for sp in SPLITS:
        img_dir, lbl_dir = ROOT / "images" / sp, ROOT / "labels" / sp
        imgs = {p.stem: p for p in img_dir.glob("*") if p.suffix.lower() in IMG_EXT}
        lbls = {p.stem: p for p in lbl_dir.glob("*.txt")}

        no_lbl, no_img = sorted(set(imgs) - set(lbls)), sorted(set(lbls) - set(imgs))
        if no_lbl:
            problems.append(f"[{sp}] {len(no_lbl)} صورة من غير Label، مثال: {no_lbl[:3]}")
        if no_img:
            problems.append(f"[{sp}] {len(no_img)} Label من غير صورة، مثال: {no_img[:3]}")

        corrupted = []
        for stem, p in imgs.items():
            try:
                with Image.open(p) as im:
                    im.verify()
            except Exception:
                corrupted.append(p.name)
        if corrupted:
            problems.append(f"[{sp}] {len(corrupted)} صورة تالفة، مثال: {corrupted[:3]}")

        cls_count, empty, bad = Counter(), 0, 0
        by_src = Counter(stem.split("__")[0] for stem in lbls)
        for stem, lp in lbls.items():
            lines = [l for l in lp.read_text(encoding="utf-8").splitlines() if l.strip()]
            empty += not lines
            for ln in lines:
                try:
                    parts = ln.split()
                    cid = int(parts[0])
                    cx, cy, w, h = map(float, parts[1:5])
                    ok = (len(parts) == 5 and cid in names
                          and 0 <= cx <= 1 and 0 <= cy <= 1 and 0 < w <= 1 and 0 < h <= 1
                          and cx - w / 2 >= -1e-5 and cx + w / 2 <= 1 + 1e-5
                          and cy - h / 2 >= -1e-5 and cy + h / 2 <= 1 + 1e-5)
                    if not ok:
                        raise ValueError
                    cls_count[names[cid]] += 1
                except Exception:
                    bad += 1
                    if bad <= 3:
                        problems.append(f"[{sp}] سطر غلط في {lp.name}: {ln}")
            if bad > 3 and stem == list(lbls)[-1]:
                problems.append(f"[{sp}] إجمالي الأسطر الغلط: {bad}")

        print(f"\n[{sp}] images={len(imgs)} labels={len(lbls)} background={empty} bad_lines={bad}")
        print("   boxes:", dict(cls_count))
        print("   per source:", dict(by_src))
        if not imgs:
            problems.append(f"[{sp}] الـ Split فاضي")
        total.update(cls_count)

    print("\nإجمالي الـ boxes:", dict(total))
    print("\n" + ("✅ كله سليم" if not problems else "⚠ مشاكل:\n" + "\n".join(" - " + p for p in problems)))


if __name__ == "__main__":
    main()
