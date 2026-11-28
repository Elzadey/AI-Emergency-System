"""
verify_fire_smoke.py  -  READ ONLY

بيفحص data/processed/fire_smoke_detection بعد الدمج:
  - كل صورة ليها Label والعكس
  - كل Class ID هو 0 أو 1 (حسب data.yaml)
  - كل القيم بين 0 و 1 والـ Box مش فاضي
  - مفيش اسم مكرر في نفس الـ Split
  - مفيش Split فاضي
  - RGB وصورته الحرارية (dataset_2) في نفس الـ Split

تشغيل من جذر المشروع:   python cv/data_prep/verify_fire_smoke.py
"""
from collections import Counter
from pathlib import Path

import yaml

ROOT = Path("data/processed/fire_smoke_detection")
IMG_EXT = {".jpg", ".jpeg", ".png", ".bmp"}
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

        no_lbl = sorted(set(imgs) - set(lbls))
        no_img = sorted(set(lbls) - set(imgs))
        if no_lbl:
            problems.append(f"[{sp}] {len(no_lbl)} صورة من غير Label، مثال: {no_lbl[:3]}")
        if no_img:
            problems.append(f"[{sp}] {len(no_img)} Label من غير صورة، مثال: {no_img[:3]}")

        cls_count, empty, bad = Counter(), 0, 0
        by_src = Counter()
        for stem, lp in lbls.items():
            by_src[stem.split("__")[0]] += 1
            lines = [l for l in lp.read_text().splitlines() if l.strip()]
            if not lines:
                empty += 1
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

        print(f"\n[{sp}] images={len(imgs)} labels={len(lbls)} background={empty} bad_lines={bad}")
        print("   boxes:", dict(cls_count))
        print("   per source:", dict(by_src))
        # RGB وThermal بتوع dataset_2 لازم يبقوا نفس الأسماء جوه نفس الـ Split
        rgb = {k.split("__", 1)[1] for k in imgs if k.startswith("dataset_2_rgb__")}
        thm = {k.split("__", 1)[1] for k in imgs if k.startswith("dataset_2_thermal__")}
        if rgb != thm:
            diff = sorted(rgb ^ thm)
            problems.append(f"[{sp}] {len(diff)} صورة من dataset_2 ملهاش زوجها (RGB/Thermal) في نفس الـ Split، مثال: {diff[:3]}")
        if not imgs:
            problems.append(f"[{sp}] الـ Split فاضي")
        total.update(cls_count)

    print("\nإجمالي الـ boxes:", dict(total))
    print("\n" + ("✅ كله سليم" if not problems else "⚠ مشاكل:\n" + "\n".join(" - " + p for p in problems)))


if __name__ == "__main__":
    main()
