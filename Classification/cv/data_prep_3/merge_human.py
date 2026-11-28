"""
merge_human.py

بيدمج dataset_1 .. dataset_5 في Dataset واحدة:
    data/processed/human_detection

الـ Classes النهائية (8) وكل واحد بيمثل حاجة مختلفة ومفيش دمج بينهم:

    0 door_closed          (dataset_5 class 0: باب مقفول)
    1 door_open_fully      (dataset_5 class 1: باب مفتوح على الآخر)
    2 door_open_partially  (dataset_5 class 2: باب مفتوح جزئيًا)
    3 eating_person        (dataset_5: شخص بياكل)
    4 standing_person      (dataset_5 'human': شخص واقف)
    5 lying_person         (dataset_5 'person': شخص نايم)
    6 head                 (dataset_1 + dataset_2: Boxes على الراس/الوش في الكراود)
    7 human                (dataset_3 + dataset_4 MOT20/MOT17: Box على الجسم كله، pedestrian)


    
  dataset_5 بتتنقل بكل Classes بتاعتها وبنفس الـ IDs، بس بأسماء واضحة. التسمية كلها في CLASS_MAP تحت.
  أي Class مش في CLASS_MAP بيتضاف زي ما هو بـ ID جديد (وبيتطبع تنبيه).
  - dataset_3 (MOT20) و dataset_4 (MOT17) صيغتهم MOTChallenge (gt/gt.txt + img1) مش YOLO،
    فبيتحولوا لـ YOLO هنا:
        * نسخة واحدة بس من كل Sequence (MOT17 فيه DPM/FRCNN/SDP بنفس الـ GT والصور، فمفيش Box بيضيع)
        * الـ Sequences هي اللي بتتقسم على train/val/test (مش الفريمات) عشان ميحصلش تسريب
        * بياخد كل الفريمات (MOT_STRIDE = 1) وكل الـ Boxes الحقيقية (conf=1، Class إنسان، من غير فلتر Visibility)
        * الـ Boxes اللي conf=0 بتتشال، إلا Class 7 (static person) لأنهم ناس حقيقيين (MOT_KEEP_IGNORED_CLASSES)
        * تقسيم MOT20 يدوي في MOT_SPLIT_OVERRIDE عشان الـ test مايبقاش أكبر من الـ train
        * الـ Sequences بتاعة test في MOT مفيهاش gt فبتتخطى
  - الـ Splits الأصلية محفوظة. Dataset YOLO مفيهاش test: val بيتقسم نصين أو بيتسحب 10% val و10% test من الـ train.
  - الصور المكررة (md5) بتتشال، والـ test له الأولوية، والـ BASE له الأولوية على الباقي.
  - Polygon بيتحول لـ Box، والـ Boxes برا الصورة بتتقص، والصفرية والأسطر الغلط بتتشال وبتتسجل.
  - مبيمسحش ولا بيعدّل أي حاجة في data/raw

تشغيل (من جذر المشروع):
    python cv/data_prep_3/merge_human.py --dry-run
    python cv/data_prep_3/merge_human.py
"""
import argparse
import configparser
import csv
import hashlib
import random
import re
import shutil
from collections import Counter, defaultdict
from pathlib import Path

import yaml

RAW = Path("data/raw/people")
OUT = Path("data/processed/human_detection")
REPORTS = Path("reports")

BASE = "dataset_5"                           # بتتحقق إنها موجودة بس. الـ IDs بتيجي من FINAL_CLASSES
# (اسم الـ Dataset، اسم الـ Class الأصلي lowercase) -> الاسم النهائي
CLASS_MAP = {
    ("dataset_5", "0"): "door_closed",
    ("dataset_5", "1"): "door_open_fully",
    ("dataset_5", "2"): "door_open_partially",
    ("dataset_5", "eating-person"): "eating_person",
    ("dataset_5", "human"): "standing_person",
    ("dataset_5", "person"): "lying_person",
    ("dataset_1", "people"): "head",                       # Boxes على الرؤوس في الكراود
    ("dataset_2", "crowd density - v1 v1"): "head",        # Boxes على الوشوش/الرؤوس في الكراود
}
MOT_CLASS = "human"                   # اسم Class الـ Box بتاع الجسم كله من MOT17 و MOT20
# ترتيب الـ IDs النهائي (0..7). أي Class جديد مش هنا بيتضاف في الآخر.
FINAL_CLASSES = ["door_closed", "door_open_fully", "door_open_partially", "eating_person",
                 "standing_person", "lying_person", "head", MOT_CLASS]
DROP_CLASSES = set()                         # أسماء Classes أصلية (lowercase) بتتشال Boxes بتاعتها (الصورة بتفضل)

# --- إعدادات MOT (dataset_3 و dataset_4) ---
MOT_HUMAN_CLASSES = {1, 7}                   # 1=pedestrian ، 7=static person (الـ 7 بيتشال لوحده لو conf=0)
MOT_MIN_VIS = 0.0                            # 0 = من غير فلتر Visibility (كل الـ Boxes الحقيقية بتتحفظ)
MOT_STRIDE = 1                               # 1 = كل الفريمات. لو عايزة تقللي الحجم: 2 أو 5
MOT_MIN_PX = 2                               # أصغر عرض/طول بالبكسل بعد القص
# Classes في MOT conf=0 فيها (Flag تجاهل في الـ Benchmark) بس هي ناس حقيقيين، فبنحتفظ بيها كـ Boxes
# 7 = static person (ناس واقفين/قاعدين ثابتين). لو عايزاها تتشال: set()
MOT_KEEP_IGNORED_CLASSES = {7}
# MOT20 الافتراضي بيطلع test = MOT20-05 (646 ألف Box أكتر من الـ train كله)، فبنوزع يدوي:
#   train = 01 + 05 | val = 02 | test = 03
MOT_SPLIT_OVERRIDE = {"MOT20-01": "train", "MOT20-05": "train", "MOT20-02": "val", "MOT20-03": "test"}

IMG_EXT = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
SPLITS = {"train": "train", "val": "val", "valid": "val", "test": "test"}
SPLIT_ORDER = ["test", "val", "train"]       # test الأول عشان لو فيه تكرار يتشال من train
CARVE_FRAC = 0.10
SEED = 42


def load_names(ds_dir):
    for yp in sorted(ds_dir.rglob("data.yaml")):
        cfg = yaml.safe_load(yp.read_text(encoding="utf-8")) or {}
        names = cfg.get("names", {})
        if isinstance(names, list):
            names = dict(enumerate(names))
        return {int(k): str(v).strip().lower() for k, v in names.items()}
    return {}


def class_of(ds, name):
    """الاسم النهائي للـ Class الأصلي (lowercase) في Dataset معينة."""
    return CLASS_MAP.get((ds, name), name)


def md5(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def natkey(t):
    return [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", t)]


def group_by_base(stems):
    groups = {}
    for st in stems:
        groups.setdefault(st.split(".rf.")[0], []).append(st)
    return groups


def split_val_in_two(stems):
    groups = group_by_base(stems)
    side, count, half = {}, 0, len(stems) / 2
    for base in sorted(groups, key=natkey):
        for st in groups[base]:
            side[st] = "val" if count < half else "test"
        count += len(groups[base])
    return side


def carve_train(stems):
    groups = group_by_base(stems)
    bases = sorted(groups, key=natkey)
    random.Random(SEED).shuffle(bases)
    n_test = n_val = len(stems) * CARVE_FRAC
    side, count = {}, 0
    for base in bases:
        s = "test" if count < n_test else "val" if count < n_test + n_val else "train"
        for st in groups[base]:
            side[st] = s
        count += len(groups[base])
    return side


def to_box(parts):
    vals = [float(x) for x in parts]
    cid = int(vals[0])
    if len(parts) == 5:
        return cid, *vals[1:5], False
    if len(parts) >= 7 and len(parts) % 2 == 1:           # Polygon
        xs, ys = vals[1::2], vals[2::2]
        x1, x2, y1, y2 = min(xs), max(xs), min(ys), max(ys)
        return cid, (x1 + x2) / 2, (y1 + y2) / 2, x2 - x1, y2 - y1, True
    raise ValueError("expected 5 values")


def parse_line(line, names):
    cid, cx, cy, w, h, poly = to_box(line.split())
    if cid not in names:
        raise ValueError("unknown class id")
    if min(cx, cy, w, h) < 0 or cx > 1 or cy > 1:
        raise ValueError("coordinates out of range")
    if w <= 0 or h <= 0:
        raise ValueError("degenerate box (zero width/height)")
    x1, x2, y1, y2 = cx - w / 2, cx + w / 2, cy - h / 2, cy + h / 2
    overflow = max(-x1, x2 - 1, -y1, y2 - 1)
    coords = f"{cx:.6f} {cy:.6f} {w:.6f} {h:.6f}" if poly else " ".join(line.split()[1:5])
    clipped = False
    if overflow > 1e-6:
        x1, x2, y1, y2 = max(0, x1), min(1, x2), max(0, y1), min(1, y2)
        if x2 - x1 < 0.002 or y2 - y1 < 0.002:
            raise ValueError("box almost entirely outside the image")
        coords = f"{(x1 + x2) / 2:.6f} {(y1 + y2) / 2:.6f} {x2 - x1:.6f} {y2 - y1:.6f}"
        clipped = True
    return names[cid], coords, clipped, overflow, poly


# ------------------------------------------------------------------ MOT
def is_mot(ds_dir):
    return not any(ds_dir.rglob("data.yaml")) and any(ds_dir.rglob("seqinfo.ini"))


def mot_box(x, y, w, h, W, H):
    x1, y1, x2, y2 = max(0.0, x), max(0.0, y), min(float(W), x + w), min(float(H), y + h)
    if x2 - x1 < MOT_MIN_PX or y2 - y1 < MOT_MIN_PX:
        return None
    return f"{(x1 + x2) / 2 / W:.6f} {(y1 + y2) / 2 / H:.6f} {(x2 - x1) / W:.6f} {(y2 - y1) / H:.6f}"


def collect_mot(d, stats, log):
    """بترجع list من (ds, seq, frame, img_path, split, [coords...]) وبتطبع Histogram للـ Classes."""
    seqs = {}
    for ini in sorted(d.rglob("seqinfo.ini")):
        seq_dir = ini.parent
        key = re.sub(r"-(dpm|frcnn|sdp)$", "", seq_dir.name, flags=re.I)
        if key in seqs:
            print(f"   {d.name}: {seq_dir.name} نسخة تانية من {key} (نفس الصور والـ GT) - اتتجاهلت")
            continue
        if not (seq_dir / "gt" / "gt.txt").exists():
            print(f"   {d.name}: {seq_dir.name} مفيهاش gt/gt.txt (Test بدون GT) - اتتجاهلت")
            continue
        seqs[key] = seq_dir

    keys = sorted(seqs, key=natkey)
    n = len(keys)
    split_of = {}
    for i, k in enumerate(keys):
        if k in MOT_SPLIT_OVERRIDE:
            split_of[k] = MOT_SPLIT_OVERRIDE[k]
        elif n >= 3 and i == n - 1:
            split_of[k] = "test"
        elif n >= 2 and i == n - (2 if n >= 3 else 1):
            split_of[k] = "val"
        else:
            split_of[k] = "train"
    print(f"{d.name}: MOT sequences -> " + ", ".join(f"{k}:{split_of[k]}" for k in keys))

    out, seen_cls = [], Counter()
    for k in keys:
        seq_dir, split = seqs[k], split_of[k]
        st = stats[(d.name, split)]
        cp = configparser.ConfigParser()
        cp.read(seq_dir / "seqinfo.ini", encoding="utf-8")
        sec = cp["Sequence"]
        W, H = int(sec["imwidth"]), int(sec["imheight"])
        imdir, ext = sec.get("imdir", "img1"), sec.get("imext", ".jpg")

        per_frame = defaultdict(list)
        for ln in (seq_dir / "gt" / "gt.txt").read_text(encoding="utf-8", errors="ignore").splitlines():
            p = ln.strip().split(",")
            if len(p) < 8:
                continue
            try:
                frame = int(float(p[0]))
                x, y, w, h = map(float, p[2:6])
                conf, cls = float(p[6]), int(float(p[7]))
                vis = float(p[8]) if len(p) > 8 else 1.0
            except ValueError:
                st["bad_lines"] += 1
                log.append(f"BAD     | {d.name} | {seq_dir.name}/gt.txt: {ln[:120]}")
                continue
            seen_cls[cls] += 1
            if (conf == 0 and cls not in MOT_KEEP_IGNORED_CLASSES) or cls not in MOT_HUMAN_CLASSES or vis < MOT_MIN_VIS:
                st["mot_boxes_filtered"] += 1
                continue
            if (frame - 1) % MOT_STRIDE:
                continue
            c = mot_box(x, y, w, h, W, H)
            if c is None:
                st["bad_lines"] += 1
                log.append(f"TINY    | {d.name} | {seq_dir.name} frame {frame}: x={x} y={y} w={w} h={h} (أصغر من {MOT_MIN_PX}px بعد القص على حدود الصورة)")
                continue
            per_frame[frame].append(c)

        for frame in sorted(per_frame):
            img = seq_dir / imdir / f"{frame:06d}{ext}"
            if not img.exists():
                st["no_image_file"] += 1
                continue
            out.append((d.name, seq_dir.name, frame, img, split, per_frame[frame]))
    print(f"   Classes في gt.txt (ID: عدد): {dict(sorted(seen_cls.items()))}  | المقبول: {sorted(MOT_HUMAN_CLASSES)}")
    return out


# ------------------------------------------------------------------ main
def main(dry_run):
    if OUT.exists() and any(OUT.iterdir()) and not dry_run:
        raise SystemExit(f"{OUT} موجود وفيه ملفات. غيّري الاسم أو امسحيه بنفسك قبل ما تعيدي.")
    if not RAW.exists():
        raise SystemExit(f"مش لاقي {RAW.resolve()}")

    all_dirs = sorted(p for p in RAW.glob("dataset_*") if p.is_dir())
    mot_dirs = [d for d in all_dirs if is_mot(d)]
    ds_dirs = [d for d in all_dirs if d not in mot_dirs]
    names_of = {d.name: load_names(d) for d in ds_dirs}
    if BASE not in names_of:
        raise SystemExit(f"الـ BASE ({BASE}) مش موجودة أو مفيهاش data.yaml")
    notes = []

    # ---- Registry: FINAL_CLASSES بالترتيب، وبعدها أي Class جديد مش في CLASS_MAP ----
    registry = {}

    def reg(n):
        if n not in registry:
            registry[n] = len(registry)

    for n in FINAL_CLASSES:
        reg(n)
    print("\nالـ Mapping (Dataset / الاسم الأصلي -> الاسم النهائي):")
    for d in ds_dirs:
        for cid in sorted(names_of[d.name]):
            n = names_of[d.name][cid]
            if n in DROP_CLASSES:
                print(f"   {d.name:10s} {n!r:28} -> (DROP)")
                continue
            t = class_of(d.name, n)
            if t not in registry:
                reg(t)
                notes.append(f"Class جديد اتضاف: {t} -> {registry[t]} (من {d.name}: {n!r}) راجعيه!")
            print(f"   {d.name:10s} {n!r:28} -> {t}  (ID {registry[t]})")
    for d in mot_dirs:
        print(f"   {d.name:10s} {'MOT class ' + str(sorted(MOT_HUMAN_CLASSES)):28} -> {MOT_CLASS}  (ID {registry[MOT_CLASS]})")
    print("Classes النهائية:", registry)
    print("YOLO datasets:", [d.name for d in ds_dirs], "| MOT datasets:", [d.name for d in mot_dirs])

    # ---- نجمع صور الـ YOLO وLabels ----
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

    newsplit = {}
    for d in ds_dirs:
        mine = [it for it in items if it[0] == d.name]
        present = {it[2] for it in mine} - {"unknown"}
        if not present or "test" in present:
            continue
        src = "val" if "val" in present else "train"
        stems = sorted({it[1].stem for it in mine if it[2] == src})
        side = split_val_in_two(stems) if src == "val" else carve_train(stems)
        for it in mine:
            if it[2] == src:
                newsplit[(d.name, str(it[1]))] = side[it[1].stem]
        cnt = Counter(side.values())
        print(f"{d.name}: مفيهاش test، قسمنا الـ {src}: " + " / ".join(f"{cnt[s]} {s}" for s in ["train", "val", "test"] if cnt[s]))
    items = [(ds, p, newsplit.get((ds, str(p)), sp), src) for ds, p, sp, src in items]
    items.sort(key=lambda x: (SPLIT_ORDER.index(x[2]) if x[2] in SPLIT_ORDER else 9,
                              0 if x[0] == BASE else 1, x[0], str(x[1])))

    stats = defaultdict(Counter)
    boxes = defaultdict(Counter)
    log, seen = [], set()

    def write_out(ds, split, img, stem, out_lines):
        if dry_run:
            return
        (OUT / "images" / split).mkdir(parents=True, exist_ok=True)
        (OUT / "labels" / split).mkdir(parents=True, exist_ok=True)
        shutil.copy2(img, OUT / "images" / split / f"{stem}{img.suffix}")
        (OUT / "labels" / split / f"{stem}.txt").write_text(
            "\n".join(out_lines) + ("\n" if out_lines else ""), encoding="utf-8")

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
                cname, coords, clipped, overflow, poly = parse_line(ln, names_of[ds])
            except Exception as e:
                bad += 1
                st["bad_lines"] += 1
                log.append(f"BAD     | {ds} | {lbl} | line {ln_no}: {ln.strip()[:120]}  ({e})")
                continue
            if cname in DROP_CLASSES:
                st["boxes_dropped_class"] += 1
                continue
            uname = class_of(ds, cname)
            if poly:
                st["polygons"] += 1
            if clipped:
                st["boxes_clipped"] += 1
                if overflow > 1e-3:
                    log.append(f"CLIPPED | {ds} | {lbl} | line {ln_no}: {ln.strip()[:120]}")
            out_lines.append(f"{registry[uname]} {coords}")
            boxes[(ds, split)][uname] += 1

        if bad and not out_lines:
            st["skipped_all_bad_lines"] += 1
            continue

        seen.add(h)
        st["kept"] += 1
        if not out_lines:
            st["background"] += 1
        write_out(ds, split, img, f"{ds}__{img.stem}", out_lines)

    # ---- MOT ----
    for d in mot_dirs:
        for ds, seq, frame, img, split, coords in collect_mot(d, stats, log):
            st = stats[(ds, split)]
            st["kept"] += 1
            boxes[(ds, split)][MOT_CLASS] += len(coords)
            write_out(ds, split, img, f"{ds}__{seq}__{frame:06d}", [f"{registry[MOT_CLASS]} {c}" for c in coords])

    # ---- تقرير ----
    print("\n" + "=" * 100)
    rows = []
    for key in sorted(stats):
        ds, split = key
        st = stats[key]
        cls = ", ".join(f"{n}: {c}" for n, c in sorted(boxes[key].items())) or "-"
        print(f"{ds:10s} {split:6s} kept={st['kept']:5d} bg={st['background']:4d} dup={st['duplicate']:4d} "
              f"no_label={st['no_label_file']:3d} bad_lines={st['bad_lines']:3d} bad_img={st['skipped_all_bad_lines']:3d} "
              f"clip={st['boxes_clipped']:4d} poly={st['polygons']:4d} drop_cls={st['boxes_dropped_class']:4d} "
              f"mot_filtered={st['mot_boxes_filtered']:6d} | {cls}")
        rows.append([ds, split, st["kept"], st["background"], st["duplicate"], st["no_label_file"],
                     st["bad_lines"], st["skipped_all_bad_lines"], st["boxes_clipped"], st["polygons"],
                     st["boxes_dropped_class"], st["mot_boxes_filtered"], cls])
    print("\nClasses النهائية:", registry)
    for n in notes:
        print("⚠", n)

    REPORTS.mkdir(exist_ok=True)
    with open(REPORTS / "merge_human_report.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["dataset", "split", "kept", "background", "duplicates", "no_label_file",
                    "bad_lines", "skipped_bad_images", "boxes_clipped", "polygons_converted",
                    "boxes_dropped_class", "mot_boxes_filtered", "boxes_per_class"])
        w.writerows(rows)
    (REPORTS / "human_skipped_lines.txt").write_text("\n".join(log), encoding="utf-8")
    print(f"\nreports/merge_human_report.csv و reports/human_skipped_lines.txt ({len(log)} سطر) اتحفظوا")

    if dry_run:
        print("\n[DRY RUN] مفيش ملفات اتكتبت.")
        return
    cfg = {"train": "images/train", "val": "images/val", "test": "images/test",
           "nc": len(registry),
           "names": {i: n for n, i in sorted(registry.items(), key=lambda x: x[1])}}
    (OUT / "data.yaml").write_text(yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True), encoding="utf-8")
    print(f"\nتم. الناتج في {OUT}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    main(ap.parse_args().dry_run)