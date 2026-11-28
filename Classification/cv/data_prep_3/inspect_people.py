"""
inspect_people.py  -  READ ONLY (مبيعدّلش ولا بيحذف أي ملف في data/raw)

بيجاوب على الأسئلة اللي الـ Audit مش بيجاوب عليها:

1) شكل كل Dataset من جوه (من غير تخمين):
       python cv/data_prep_3/inspect_people.py
   بيطبع لكل dataset_*: الفولدرات (لحد عمق 3)، عدد الملفات حسب الامتداد، أسماء الـ Classes من data.yaml،
   أول سطور من README (فيها غالبًا المصدر والـ License)، وعينة من أسطر الـ Labels.
   ولو لقى MOTChallenge (gt.txt) بيطبع الصيغة وتوزيع الـ Classes فيها.
   بيتحفظ كمان في reports/people_inspect/structure.txt

2) صور من كل Class (عشان نعرف الـ Class ده بيمثل إيه فعلًا):
       python cv/data_prep_3/inspect_people.py --preview dataset_5
       python cv/data_prep_3/inspect_people.py --preview dataset_1 --n 9
   بيعمل لكل Class صورة واحدة (Contact Sheet) فيها عينة صور والـ Boxes بتاعت الـ Class ده بالأحمر،
   في reports/people_inspect/<dataset>_class_<id>_<name>.jpg

3) أحجام الـ Boxes بالبكسل لكل Class (عشان نعرف لو الـ Boxes نقط/رؤوس صغيرة جدًا ولا أشخاص):
       python cv/data_prep_3/inspect_people.py --stats dataset_2
   بيحسب على عينة (400 صورة) الـ median والـ p10/p90 للعرض والطول، ونسبة الـ Boxes اللي أصغر ضلع فيها
   أقل من 8 و16 و32 بكسل. (YOLO بيتعلم كويس Boxes أكبر من حوالي 16 بكسل في صورة 640)
"""
import argparse
import random
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import yaml
from PIL import Image, ImageDraw

RAW = Path("data/raw/people")
OUT = Path("reports/people_inspect")
IMG_EXT = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
MAX_DIRS_PRINTED = 45


# ----------------------------------------------------------------------------- helpers
def load_names(ds_dir):
    for yp in sorted(ds_dir.rglob("data.yaml")):
        cfg = yaml.safe_load(yp.read_text(encoding="utf-8", errors="ignore")) or {}
        names = cfg.get("names", {})
        if isinstance(names, list):
            names = dict(enumerate(names))
        return yp, {int(k): str(v) for k, v in names.items()}
    return None, {}


class Tee:
    """بيطبع على الشاشة وفي نفس الوقت بيجمّع النص عشان نحفظه."""
    def __init__(self):
        self.lines = []

    def __call__(self, text=""):
        print(text)
        self.lines.append(str(text))


# ----------------------------------------------------------------------------- 1) structure
def inspect_dataset(ds, say):
    say("\n" + "=" * 90 + f"\n{ds.name}\n" + "=" * 90)
    files = [p for p in ds.rglob("*") if p.is_file()]
    ext = Counter(p.suffix.lower() or "(none)" for p in files)
    say(f"files: {len(files)} | by extension: {dict(ext.most_common(8))}")

    dirs = sorted(p for p in ds.rglob("*") if p.is_dir() and len(p.relative_to(ds).parts) <= 3)
    for d in dirs[:MAX_DIRS_PRINTED]:
        depth = len(d.relative_to(ds).parts)
        n_files = sum(1 for x in d.iterdir() if x.is_file())
        say("  " * depth + f"{d.name}/  ({n_files} files)")
    if len(dirs) > MAX_DIRS_PRINTED:
        say(f"  ... (+{len(dirs) - MAX_DIRS_PRINTED} folders)")

    yp, names = load_names(ds)
    if yp:
        say(f"\ndata.yaml: {yp.relative_to(ds)}")
        say(f"classes  : {names}")
    else:
        say("\ndata.yaml: مش موجود")

    for readme in sorted(ds.rglob("README*"))[:2]:
        say(f"\n--- {readme.name} (أول 12 سطر) ---")
        for ln in readme.read_text(encoding="utf-8", errors="ignore").splitlines()[:12]:
            say("   " + ln[:140])

    # YOLO-style labels
    lbls = [p for p in files if p.suffix.lower() == ".txt" and "labels" in [x.lower() for x in p.parts]]
    if lbls:
        say(f"\nlabel files (YOLO-style): {len(lbls)}")
        widths = Counter()
        for p in random.Random(0).sample(lbls, min(300, len(lbls))):
            for ln in p.read_text(errors="ignore").splitlines()[:5]:
                widths[len(ln.split())] += 1
        say(f"values per line (عينة): {dict(widths)}   (5 = Box عادي، أكتر من كده = Polygon)")
        for p in random.Random(1).sample(lbls, min(2, len(lbls))):
            say(f"  {p.name}: " + " || ".join(l[:70] for l in p.read_text(errors="ignore").splitlines()[:2]))

    # MOTChallenge
    gts = sorted(p for p in files if p.name.lower() == "gt.txt")
    if gts:
        say(f"\nMOTChallenge gt.txt: {len(gts)} ملف (واحد لكل Sequence)")
        g = gts[0]
        say(f"  مثال: {g.relative_to(ds)}")
        rows = [l.split(",") for l in g.read_text(errors="ignore").splitlines() if l.strip()]
        for r in rows[:3]:
            say("    " + ",".join(r))
        say("  الأعمدة: frame, id, left, top, width, height, conf(flag), class, visibility")
        if rows and len(rows[0]) >= 8:
            say(f"  توزيع الـ class (العمود 8) في الملف ده: {dict(Counter(r[7] for r in rows))}")
            say(f"  توزيع الـ conf/flag (العمود 7): {dict(Counter(r[6] for r in rows))}")
        ini = g.parent.parent / "seqinfo.ini"
        if ini.exists():
            say("  seqinfo.ini: " + " | ".join(l.strip() for l in ini.read_text(errors="ignore").splitlines()[1:8] if "=" in l))
        n_img = sum(1 for p in files if p.suffix.lower() in IMG_EXT)
        say(f"  إجمالي الصور في الـ Dataset: {n_img}")

    # أي صيغة تانية (VOC xml / json / csv)
    other = {e: c for e, c in ext.items() if e in {".xml", ".json", ".csv", ".mat", ".npy"}}
    if other:
        say(f"\nصيغ Annotations تانية: {other}")
        for e in other:
            sample = next(p for p in files if p.suffix.lower() == e)
            say(f"  مثال {e}: {sample.relative_to(ds)}")


# ----------------------------------------------------------------------------- 2) preview
def parse_boxes(path):
    """(class_id, cx, cy, w, h) لكل سطر. بيحوّل الـ Polygon لـ Box ويتجاهل الأسطر المش مفهومة."""
    out = []
    for ln in path.read_text(errors="ignore").splitlines():
        parts = ln.split()
        try:
            v = [float(x) for x in parts]
        except ValueError:
            continue
        if len(v) == 5:
            out.append((int(v[0]), *v[1:5]))
        elif len(v) >= 7 and len(v) % 2 == 1:
            xs, ys = v[1::2], v[2::2]
            out.append((int(v[0]), (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, max(xs) - min(xs), max(ys) - min(ys)))
    return out


def preview(ds_name, n, say):
    ds = RAW / ds_name
    if not ds.exists():
        sys.exit(f"مش لاقي {ds.resolve()}")
    _, names = load_names(ds)

    images, labels = {}, {}
    for p in ds.rglob("*"):
        if not p.is_file():
            continue
        parts = [x.lower() for x in p.parts]
        if p.suffix.lower() in IMG_EXT and "images" in parts:
            images[p.stem] = p
        elif p.suffix.lower() == ".txt" and "labels" in parts:
            labels[p.stem] = p
    if not labels:
        sys.exit("مفيش Labels بصيغة YOLO في الـ Dataset دي (شغّلي الأمر من غير --preview وشوفي الصيغة).")

    per_class = defaultdict(list)
    box_counts = Counter()
    for stem, lp in labels.items():
        if stem not in images:
            continue
        cls_here = Counter(b[0] for b in parse_boxes(lp))
        for c, k in cls_here.items():
            per_class[c].append((stem, k))
            box_counts[c] += k

    OUT.mkdir(parents=True, exist_ok=True)
    rng = random.Random(0)
    TW, TH, COLS = 360, 270, 3
    for cid in sorted(per_class):
        cname = names.get(cid, "?")
        entries = per_class[cid]
        pick = rng.sample(entries, min(n, len(entries)))
        rows_n = (len(pick) + COLS - 1) // COLS
        sheet = Image.new("RGB", (COLS * TW, rows_n * TH + 28), "white")
        d0 = ImageDraw.Draw(sheet)
        avg = box_counts[cid] / len(entries)
        d0.text((6, 7), f"{ds_name} | class {cid} = '{cname}' | {box_counts[cid]} boxes in {len(entries)} images "
                        f"(avg {avg:.1f}/image) | red = this class", fill="black")
        for i, (stem, _) in enumerate(pick):
            im = Image.open(images[stem]).convert("RGB")
            W, H = im.size
            dr = ImageDraw.Draw(im)
            for c, cx, cy, w, h in parse_boxes(labels[stem]):
                box = [(cx - w / 2) * W, (cy - h / 2) * H, (cx + w / 2) * W, (cy + h / 2) * H]
                dr.rectangle(box, outline="red" if c == cid else "#bbbbbb", width=max(2, W // 300) if c == cid else 1)
            im.thumbnail((TW, TH))
            sheet.paste(im, ((i % COLS) * TW, 28 + (i // COLS) * TH))
        safe = re.sub(r"[^\w\-]+", "_", cname)
        out = OUT / f"{ds_name}_class_{cid}_{safe}.jpg"
        sheet.save(out, quality=88)
        say(f"class {cid} '{cname}': {box_counts[cid]} boxes في {len(entries)} صورة (متوسط {avg:.1f}/صورة)  ->  {out}")


def index_dataset(ds):
    images, labels = {}, {}
    for p in ds.rglob("*"):
        if not p.is_file():
            continue
        parts = [x.lower() for x in p.parts]
        if p.suffix.lower() in IMG_EXT and "images" in parts:
            images[p.stem] = p
        elif p.suffix.lower() == ".txt" and "labels" in parts:
            labels[p.stem] = p
    return images, labels


def stats(ds_name, say, sample=400):
    ds = RAW / ds_name
    if not ds.exists():
        sys.exit(f"مش لاقي {ds.resolve()}")
    _, names = load_names(ds)
    images, labels = index_dataset(ds)
    stems = sorted(s for s in labels if s in images)
    if not stems:
        sys.exit("مفيش Labels بصيغة YOLO في الـ Dataset دي.")
    pick = random.Random(0).sample(stems, min(sample, len(stems)))

    sizes, per = Counter(), defaultdict(lambda: {"w": [], "h": []})
    for st in pick:
        with Image.open(images[st]) as im:
            W, H = im.size
        sizes[(W, H)] += 1
        for c, cx, cy, w, h in parse_boxes(labels[st]):
            per[c]["w"].append(w * W)
            per[c]["h"].append(h * H)

    def pct(v, q):
        v = sorted(v)
        return v[min(len(v) - 1, int(q * len(v)))]

    say(f"\n{ds_name}: عينة {len(pick)} صورة من {len(stems)} | أحجام الصور الأكتر شيوعًا: {sizes.most_common(3)}")
    for c in sorted(per):
        ws, hs = per[c]["w"], per[c]["h"]
        mins = [min(a, b) for a, b in zip(ws, hs)]
        n = len(mins)
        small = {t: 100 * sum(m < t for m in mins) / n for t in (8, 16, 32)}
        say(f"  class {c} '{names.get(c, '?')}': {n} boxes | "
            f"عرض px median {pct(ws, .5):.0f} (p10 {pct(ws, .1):.0f} / p90 {pct(ws, .9):.0f}) | "
            f"طول px median {pct(hs, .5):.0f} (p10 {pct(hs, .1):.0f} / p90 {pct(hs, .9):.0f})")
        say(f"           أصغر ضلع أقل من 8px: {small[8]:.0f}% | أقل من 16px: {small[16]:.0f}% | أقل من 32px: {small[32]:.0f}%")


# ----------------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--preview", metavar="DATASET", help="مثال: dataset_5")
    ap.add_argument("--n", type=int, default=6, help="عدد الصور في كل Contact Sheet")
    ap.add_argument("--stats", metavar="DATASET", help="أحجام الـ Boxes بالبكسل. مثال: dataset_2")
    args = ap.parse_args()
    say = Tee()

    if not RAW.exists():
        sys.exit(f"Dataset directory not found: {RAW.resolve()}")

    if args.stats:
        stats(args.stats, say)
        print("\nREAD ONLY: مفيش ملفات اتغيرت.")
        return

    if args.preview:
        preview(args.preview, args.n, say)
        print("\nREAD ONLY: مفيش ملفات اتغيرت. افتحي الصور من reports/people_inspect/")
        return

    datasets = sorted(p for p in RAW.glob("dataset_*") if p.is_dir())
    say(f"PEOPLE DATASETS INSPECTION  |  {RAW.resolve()}  |  found: {[d.name for d in datasets]}")
    for ds in datasets:
        inspect_dataset(ds, say)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "structure.txt").write_text("\n".join(say.lines), encoding="utf-8")
    print(f"\nاتحفظ كمان في {OUT / 'structure.txt'}\nREAD ONLY: مفيش ملفات اتغيرت.")


if __name__ == "__main__":
    main()