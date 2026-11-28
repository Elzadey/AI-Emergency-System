"""
inspect_tabular.py  -  READ ONLY (مبيعدّلش ولا بيحذف أي ملف في data/raw)

بيكشف فيه إيه جوه data/raw/emergency_scenarios/dataset_* من غير تخمين:
  - شكل الفولدرات وعدد الملفات حسب الامتداد
  - كل الملفات اللي ليها نفس الأعمدة (نفس الصيغة) بتتجمع في Group واحد (مفيد لو فيه مئات الملفات: ملف لكل Scenario)
  - لكل Group: عدد الملفات، عدد الصفوف لكل ملف، أسماء الأعمدة، ولكل عمود: النوع، % الفاضي، عدد القيم المختلفة،
    min / max / mean، وأكتر القيم تكرارًا
  - علامات مشاكل محتملة لكل عمود: constant / mostly_missing / numeric_as_text / date_like / has_negative / id_like
  - صفوف مكررة، وأعمدة مكررة الاسم
  - ملفات النص اللي مش جداول (README وغيره): أول سطور منها
  - الملفات الثنائية/المغلقة (.pth وغيرها): بتتعد بس

تشغيل من جذر المشروع:
    python cv/data_prep_4/inspect_tabular.py
    python cv/data_prep_4/inspect_tabular.py --dataset dataset_2

الناتج: بيتطبع على الشاشة، وبيتحفظ في reports/emergency_inspect/structure.txt و columns_summary.csv
"""
import argparse
import csv
import sys
from collections import Counter, defaultdict
from pathlib import Path

import pandas as pd

RAW = Path("data/raw/emergency_scenarios")
OUT = Path("reports/emergency_inspect")
TABLE_EXT = {".csv", ".tsv", ".txt", ".dat", ".xlsx", ".xlsm", ".xls", ".json", ".parquet"}
SAMPLE_FILES = 3            # كام ملف من كل Group بنقراه كامل للإحصائيات
MAX_ROWS = 200_000          # أقصى عدد صفوف بنقراه من الملف الواحد
MAX_FILES_SCAN = 1500       # أقصى عدد ملفات بنفحص أعمدتها لكل Dataset
MAX_DIRS_PRINTED = 40


class Tee:
    def __init__(self):
        self.lines = []

    def __call__(self, text=""):
        print(text)
        self.lines.append(str(text))


# ----------------------------------------------------------------------------- reading
def read_head_text(path, n=6):
    for enc in ("utf-8", "latin-1"):
        try:
            with open(path, "r", encoding=enc) as f:
                return [next(f).rstrip("\n")[:160] for _ in range(n)]
        except StopIteration:
            with open(path, "r", encoding=enc) as f:
                return [l.rstrip("\n")[:160] for l in f][:n]
        except UnicodeDecodeError:
            continue
    return None                                    # ملف ثنائي


def sniff_delimiter(path):
    for enc in ("utf-8", "latin-1"):
        try:
            with open(path, "r", encoding=enc) as f:
                sample = f.read(4096)
            return csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter, enc
        except UnicodeDecodeError:
            continue
        except csv.Error:
            return None, enc
    return None, None


def load_table(path, nrows=MAX_ROWS, header_only=False, sheet=0):
    """بترجع DataFrame أو None لو الملف مش جدول."""
    suf = path.suffix.lower()
    n = 0 if header_only else nrows
    try:
        if suf in (".csv", ".tsv", ".txt", ".dat"):
            delim, enc = sniff_delimiter(path)
            if suf == ".tsv":
                delim = "\t"
            if delim is None:
                return None
            df = pd.read_csv(path, sep=delim, nrows=n, encoding=enc, on_bad_lines="skip", low_memory=False)
            return df if df.shape[1] >= 2 else None
        if suf in (".xlsx", ".xlsm", ".xls"):
            return pd.read_excel(path, sheet_name=sheet, nrows=n)
        if suf == ".json":
            df = pd.read_json(path)
            return df.head(n) if n else df.head(0)
        if suf == ".parquet":
            df = pd.read_parquet(path)
            return df.head(n) if n else df.head(0)
    except Exception:
        return None
    return None


def count_data_rows(path):
    """عدد الصفوف بسرعة لملفات النص (من غير الـ Header)."""
    try:
        with open(path, "rb") as f:
            return max(sum(1 for _ in f) - 1, 0)
    except OSError:
        return None


# ----------------------------------------------------------------------------- column analysis
def analyse_column(s):
    n = len(s)
    miss = s.isna().mean() * 100 if n else 0
    nun = s.nunique(dropna=True)
    info = {"dtype": str(s.dtype), "missing_pct": round(miss, 1), "n_unique": int(nun),
            "min": "", "max": "", "mean": "", "top": "", "flags": []}
    nonnull = s.dropna()
    if pd.api.types.is_numeric_dtype(s) and not pd.api.types.is_bool_dtype(s):
        if len(nonnull):
            info["min"], info["max"], info["mean"] = nonnull.min(), nonnull.max(), round(float(nonnull.mean()), 4)
            if nonnull.min() < 0:
                info["flags"].append("has_negative")
    else:
        top = nonnull.astype(str).value_counts().head(4)
        info["top"] = ", ".join(f"{k[:25]}({v})" for k, v in top.items())
        if len(nonnull):
            as_num = pd.to_numeric(nonnull.astype(str).str.replace(",", ".", regex=False), errors="coerce")
            if as_num.notna().mean() > 0.8:
                info["flags"].append("numeric_as_text")
            else:
                try:
                    dt = pd.to_datetime(nonnull.astype(str).head(200), errors="coerce", format="mixed")
                    if dt.notna().mean() > 0.9:
                        info["flags"].append("date_like")
                except Exception:
                    pass
    if n > 1 and nun == 1:
        info["flags"].append("constant")
    if miss > 50:
        info["flags"].append("mostly_missing")
    if n > 20 and nun == n:
        info["flags"].append("id_like")
    return info


def fmt(v):
    return f"{v:.4g}" if isinstance(v, float) else str(v)


# ----------------------------------------------------------------------------- per dataset
def inspect_dataset(ds, say, csv_rows):
    say("\n" + "=" * 96 + f"\n{ds.name}\n" + "=" * 96)
    files = [p for p in ds.rglob("*") if p.is_file()]
    if not files:
        say("الفولدر فاضي. شغّلي سكربت التحميل الأول.")
        return
    ext = Counter(p.suffix.lower() or "(none)" for p in files)
    say(f"files: {len(files)} | by extension: {dict(ext.most_common(10))}")
    total_mb = sum(p.stat().st_size for p in files) / 1e6
    say(f"total size: {total_mb:.1f} MB")

    dirs = sorted(p for p in ds.rglob("*") if p.is_dir() and len(p.relative_to(ds).parts) <= 3)
    for d in dirs[:MAX_DIRS_PRINTED]:
        depth = len(d.relative_to(ds).parts)
        say("  " * depth + f"{d.name}/  ({sum(1 for x in d.iterdir() if x.is_file())} files)")
    if len(dirs) > MAX_DIRS_PRINTED:
        say(f"  ... (+{len(dirs) - MAX_DIRS_PRINTED} folders)")

    # ---- نجمّع الملفات اللي ليها نفس الأعمدة ----
    groups = defaultdict(list)                     # key -> [(path, sheet)]
    text_files, binary = [], Counter()
    scanned = 0
    for p in sorted(files):
        suf = p.suffix.lower()
        if suf not in TABLE_EXT or p.name.lower().startswith("readme"):
            if suf in {".md", ".txt", ".rtf", ".docx", ".pdf"} or p.name.lower().startswith("readme"):
                text_files.append(p)
            else:
                binary[suf or "(none)"] += 1
            continue
        if scanned >= MAX_FILES_SCAN:
            binary[f"{suf} (not scanned: limit)"] += 1
            continue
        scanned += 1
        sheets = [0]
        if suf in (".xlsx", ".xlsm", ".xls"):
            try:
                sheets = pd.ExcelFile(p).sheet_names
            except Exception:
                binary[suf + " (unreadable)"] += 1
                continue
        for sh in sheets:
            head = load_table(p, header_only=True, sheet=sh)
            if head is None:
                text_files.append(p)
                continue
            key = (suf, tuple(map(str, head.columns)), sh if suf.startswith(".xls") else None)
            groups[key].append((p, sh))

    say(f"\nجداول: {sum(len(v) for v in groups.values())} ملف/Sheet في {len(groups)} Group (نفس الأعمدة = Group واحد)")

    for gi, (key, members) in enumerate(sorted(groups.items(), key=lambda kv: -len(kv[1])), 1):
        suf, cols, sheet = key
        say("\n" + "-" * 96)
        label = f"Group {gi}: {len(members)} ملف {suf}" + (f" | sheet '{sheet}'" if sheet is not None else "")
        say(label)
        say(f"  مثال: {members[0][0].relative_to(ds)}" + (f"  (+{len(members) - 1} زيه)" if len(members) > 1 else ""))
        if len({m[0].parent for m in members}) > 1:
            say(f"  موزعين على {len({m[0].parent for m in members})} فولدر")

        if suf in (".csv", ".tsv", ".txt", ".dat"):
            rows = [count_data_rows(m[0]) for m in members]
            rows = sorted(r for r in rows if r is not None)
            if rows:
                say(f"  صفوف لكل ملف: min {rows[0]} | median {rows[len(rows) // 2]} | max {rows[-1]} | إجمالي {sum(rows)}")

        frames, dups = [], 0
        for p, sh in members[:SAMPLE_FILES]:
            df = load_table(p, sheet=sh)
            if df is not None:
                frames.append(df)
                dups += int(df.duplicated().sum())        # بنحسب التكرار جوه كل ملف لوحده
        if not frames:
            continue
        df = pd.concat(frames, ignore_index=True)
        dup_cols = [c for c, k in Counter(map(str, df.columns)).items() if k > 1]
        say(f"  إحصائيات من {len(frames)} ملف عينة ({len(df)} صف) | صفوف مكررة بالكامل (جوه نفس الملف): {dups}"
            + (f" | أعمدة مكررة الاسم: {dup_cols}" if dup_cols else ""))
        say(f"  {'column':34s} {'dtype':10s} {'miss%':>6s} {'uniq':>7s}  min / max / mean  أو أكتر القيم  | flags")
        for c in df.columns:
            col = df[c] if str(c) not in dup_cols else df.loc[:, c].iloc[:, 0]
            a = analyse_column(col)
            rng = (f"{fmt(a['min'])} / {fmt(a['max'])} / {fmt(a['mean'])}" if a["mean"] != "" else a["top"])
            say(f"  {str(c)[:34]:34s} {a['dtype'][:10]:10s} {a['missing_pct']:6.1f} {a['n_unique']:7d}  {rng[:70]}"
                + (f"  | {', '.join(a['flags'])}" if a["flags"] else ""))
            csv_rows.append([ds.name, gi, str(members[0][0].relative_to(ds)), len(members), c, a["dtype"],
                             a["missing_pct"], a["n_unique"], a["min"], a["max"], a["mean"], ";".join(a["flags"])])
        say("  أول 3 صفوف:")
        for line in df.head(3).to_string(max_colwidth=18).splitlines()[:5]:
            say("    " + line[:150])

    # ---- ملفات نص / مش جداول ----
    if text_files:
        say("\n" + "-" * 96 + f"\nملفات نص / مش جداول: {len(text_files)}")
        for p in text_files[:6]:
            head = read_head_text(p)
            say(f"\n  {p.relative_to(ds)}")
            for l in (head or ["(ثنائي)"])[:6]:
                say("     " + l)
    if binary:
        say(f"\nملفات تانية (بتتعد بس): {dict(binary)}")


# ----------------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", help="مثال: dataset_2 (الافتراضي: كل الـ Datasets)")
    args = ap.parse_args()
    if not RAW.exists():
        sys.exit(f"Dataset directory not found: {RAW.resolve()}")

    datasets = sorted(p for p in RAW.glob("dataset_*") if p.is_dir())
    if args.dataset:
        datasets = [d for d in datasets if d.name == args.dataset]
    say, rows = Tee(), []
    say(f"EMERGENCY SCENARIOS INSPECTION | {RAW.resolve()} | found: {[d.name for d in datasets]}")
    for ds in datasets:
        inspect_dataset(ds, say, rows)

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "structure.txt").write_text("\n".join(say.lines), encoding="utf-8")
    with open(OUT / "columns_summary.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["dataset", "group", "example_file", "n_files", "column", "dtype", "missing_pct",
                    "n_unique", "min", "max", "mean", "flags"])
        w.writerows(rows)
    print(f"\nاتحفظ في {OUT / 'structure.txt'} و {OUT / 'columns_summary.csv'}\nREAD ONLY: مفيش ملفات اتغيرت.")


if __name__ == "__main__":
    main()
