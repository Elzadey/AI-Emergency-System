"""
merge_emergency.py   (data_prep_4)

بيحوّل dataset_1 (Pathfinder / Zenodo) و dataset_2 (Mendeley) لجداول نضيفة وموحدة في:
    data/processed/emergency_scenarios/

الجداول الناتجة:
  scenario_summary.csv          صف لكل سيناريو/تشغيلة (من المصدرين): عدد الأشخاص، زمن الإخلاء (t50/t90/كامل)،
                                 أقصى pushed/stampede (dataset_2)، ومعاملات التجربة (experiment/parameter/temperature_band)
  scenario_group_summary.csv    نفس الجدول مجمّع حسب معاملات التجربة (متوسط الأزمنة، نسبة الإخلاء الكامل...)
  evacuation_curves.csv         منحنى الإخلاء لكل سيناريو (long): time, remaining, evacuated (+ normal/pushed/stampede)
  agent_details.csv             dataset_2 details_data: موقع/سرعة/حالة/مشاعر كل شخص في كل Step
  agent_details_summary.csv     ملخص لكل ملف details
  pathfinder_floor_occupancy.csv  عدد الأشخاص في كل دور عبر الزمن (من ملفات rooms)
  pathfinder_rooms_summary.csv    لكل غرفة: الدور، الأشخاص في البداية/الأقصى
  pathfinder_doors_summary.csv    لكل باب/مخرج: الدور، العرض (متر)، إجمالي الاستخدام، الأقصى في Step واحد
  experimental_drill_initial_occupants_by_floor.csv
  data_dictionary.md            وصف الأعمدة والافتراضات

افتراضات (بتتطبع في الـ dry-run ومتسجلة في data_dictionary.md):
  - dataset_2: total_agents = عدد الأشخاص اللي لسه جوه (بيقل لما حد يخرج)، فـ n_people = total + evacuated في أول Step.
    السكربت بيتحقق من ده على كل تشغيلة (total + evacuated ثابت) وبيعدّ المخالفات.
  - dataset_2: الـ step مش معروف بكام ثانية (مفيش وصف في الملفات)، فالأزمنة هناك بوحدة step (time_unit = "step").
  - pushed_agents / stampede_agents: بناخد أقصى قيمة على مدار الـ Steps (ممكن تكون تراكمية).
  - التجربة الحقيقية (experimental drill): remaining = n_people - cumulative_exited، و n_people = مجموع initial_occupants.

تشغيل (من جذر المشروع):
    python cv/data_prep_4/merge_emergency.py --dry-run     # قراءة وفحص وطباعة بس
    python cv/data_prep_4/merge_emergency.py               # الكتابة الفعلية
    python cv/data_prep_4/merge_emergency.py --skip-agents # من غير agent_details.csv (الأكبر حجمًا)
مبيمسحش ولا بيعدّل أي حاجة في data/raw.
"""
import argparse
import csv
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

RAW = Path("data/raw/emergency_scenarios")
OUT = Path("data/processed/emergency_scenarios")
D1, D2 = RAW / "dataset_1", RAW / "dataset_2"

FLOOR_RE = re.compile(r"^Floor\s+(-?\d+(?:[.,]\d+)?)\s*m\s*->\s*(.+)$")
D2_CURVE_COLS = ["step", "total_agents", "evacuated_agents"]
D2_EXTRA_COLS = ["normal_agents", "pushed_agents", "stampede_agents"]
D2_AGENT_COLS = ["step", "agent_id", "pos_x", "pos_y", "speed", "state", "emotion_value", "emotion"]


# ----------------------------------------------------------------------------- helpers
def to_float(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return np.nan


def is_num(x):
    return not np.isnan(to_float(x))


def clean_cell(c):
    return c.strip().strip('"').strip()


def read_rows(path):
    for enc in ("utf-8-sig", "latin-1"):
        try:
            with open(path, "r", encoding=enc, newline="") as f:
                return list(csv.reader(f, skipinitialspace=True))
        except UnicodeDecodeError:
            continue
    raise ValueError(f"can't decode {path}")


def split_floor_name(name):
    m = FLOOR_RE.match(name)
    if not m:
        return np.nan, name
    return float(m.group(1).replace(",", ".")), m.group(2).strip()


def first_time(time, cond):
    idx = np.flatnonzero(cond)
    return float(time[idx[0]]) if len(idx) else np.nan


def curve_metrics(time, remaining, exited, n_people):
    time, remaining, exited = map(np.asarray, (time, remaining, exited))
    done = remaining <= 0
    return {
        "n_people": int(n_people),
        "last_time": float(time[-1]),
        "evacuated_final": int(exited[-1]),
        "pct_evacuated": round(float(exited[-1]) / n_people, 4) if n_people else np.nan,
        "completed": bool(done[-1]),
        "t50": first_time(time, exited >= 0.5 * n_people),
        "t90": first_time(time, exited >= 0.9 * n_people),
        "t_complete": first_time(time, done),
    }


def temp_label(folder):
    if "≤" in folder:
        return "le_15C"
    if "≥" in folder:
        return "ge_28C"
    if "~" in folder:
        return "15C_to_28C"
    return re.sub(r"[^A-Za-z0-9_]+", "_", folder)


def ascii_id(*parts):
    s = "__".join(p for p in parts if p != "")
    return re.sub(r"[^A-Za-z0-9_.~\-]+", "_", s)


# ----------------------------------------------------------------------------- Pathfinder (TECI) parser
def parse_teci(path):
    """بيقرا ملف Pathfinder: السطر الأول = أسماء الكميات، وبعده أسطر Header (اسم العنصر/ID/النوع/الوحدة)، وبعدين بيانات الزمن.
    بيكتشف الـ Header بالـ Regex مش بعدد أسطر ثابت."""
    rows = [[clean_cell(c) for c in r] for r in read_rows(path)]
    attr = rows[0]
    tcol = next((j for j, v in enumerate(attr) if v.lower() == "time"), None)
    if tcol is None:
        raise ValueError(f"{path.name}: مفيش عمود 'Time' في أول سطر. أول الأعمدة: {attr[:8]}")
    start = next((i for i in range(1, len(rows)) if len(rows[i]) > tcol and is_num(rows[i][tcol])), None)
    if start is None:
        raise ValueError(f"{path.name}: مفيش صفوف زمن رقمية")
    header = rows[1:start]
    name_row = max(header, key=lambda r: sum(bool(FLOOR_RE.match(c)) for c in r), default=[])
    ncols = len(attr)
    body = rows[start:]
    data = np.full((len(body), ncols), np.nan)
    for i, r in enumerate(body):
        for j in range(min(len(r), ncols)):
            data[i, j] = to_float(r[j])
    data = data[~np.isnan(data[:, tcol])]
    names = [name_row[j] if j < len(name_row) else "" for j in range(ncols)]
    return {"attr": attr, "names": names, "tcol": tcol, "data": data, "n_header": len(header), "file": path.name}


def col_of(p, attr_name):
    j = next((j for j, a in enumerate(p["attr"]) if a == attr_name), None)
    if j is None:
        raise ValueError(f"{p['file']}: مفيش عمود '{attr_name}'")
    return p["data"][:, j]


def process_pathfinder(say, notes):
    sim = sorted((D1).rglob("scenario_*_*.csv"))
    groups = defaultdict(dict)
    for f in sim:
        m = re.match(r"^(scenario_.+)_(doors|rooms)\.csv$", f.name)
        if m:
            groups[m.group(1)][m.group(2)] = f
    out = {"curves": [], "summary": [], "floors": [], "rooms": [], "doors": []}

    for scen, files in sorted(groups.items()):
        parsed = {k: parse_teci(v) for k, v in files.items()}
        base = parsed.get("rooms") or parsed.get("doors")
        for k, p in parsed.items():
            t = p["data"][:, p["tcol"]]
            dt = np.median(np.diff(t)) if len(t) > 1 else np.nan
            say(f"   {scen} [{k}]: header_rows={p['n_header']} | cols={len(p['attr'])} | time {t[0]:.0f}..{t[-1]:.0f} s | {len(t)} rows | median dt {dt:.2f}s")
        t = base["data"][:, base["tcol"]]
        rem, ext = col_of(base, "Remaining (Total)"), col_of(base, "Exited (Total)")
        n_people = int(round(rem[0] + ext[0]))
        sid = f"d1__{scen}"
        for i in range(len(t)):
            out["curves"].append({"scenario_id": sid, "source": "dataset_1", "time": t[i], "time_unit": "s",
                                  "remaining": rem[i], "evacuated": ext[i]})
        out["summary"].append({"source": "dataset_1", "scenario_id": sid, "experiment": "pathfinder_simulation",
                               "parameter": scen, "temperature_band": "", "run": "", "time_unit": "s",
                               "relative_path": str(files.get("rooms", files.get("doors")).relative_to(D1)),
                               **curve_metrics(t, rem, ext, n_people)})

        if "rooms" in parsed:                                       # الغرف والأدوار
            p = parsed["rooms"]
            T = len(t)
            floors = defaultdict(lambda: np.zeros(T))
            for j in [j for j, a in enumerate(p["attr"]) if a == "Occupant Count"]:
                fl, nm = split_floor_name(p["names"][j])
                col = p["data"][:, j]
                floors[fl] += np.nan_to_num(col)
                out["rooms"].append({"scenario_id": sid, "floor_m": fl, "room": nm,
                                     "initial_occupants": col[0], "max_occupants": np.nanmax(col)})
            for fl, arr in floors.items():
                out["floors"] += [{"scenario_id": sid, "time_s": t[i], "floor_m": fl, "occupants": arr[i]} for i in range(T)]

        if "doors" in parsed:                                       # الأبواب والمخارج
            p = parsed["doors"]
            usage, width = defaultdict(list), defaultdict(list)
            for j, a in enumerate(p["attr"]):
                if a == "Time Step Usage":
                    usage[p["names"][j]].append(p["data"][:, j])
                elif a == "Width":
                    width[p["names"][j]].append(p["data"][:, j])
            for name, series_list in usage.items():
                for k, col in enumerate(series_list):
                    fl, nm = split_floor_name(name)
                    w = width.get(name, [])
                    out["doors"].append({"scenario_id": sid, "floor_m": fl, "element": nm if k == 0 else f"{nm}#{k + 1}",
                                         "type": "exit" if re.match(r"(?i)exit", nm) else "door",
                                         "width_m": float(np.nanmedian(w[k])) if k < len(w) else np.nan,
                                         "total_usage": float(np.nansum(col)), "max_usage_in_step": float(np.nanmax(col))})

    # التجربة الحقيقية
    init = None
    ev_files = sorted(D1.rglob("experimental_drill_evacuation.csv"))
    init_files = sorted(D1.rglob("experimental_drill_initial_occupants_by_floor.csv"))
    if ev_files:
        e = pd.read_csv(ev_files[0])
        init = pd.read_csv(init_files[0]) if init_files else None
        n_people = int(max(init["initial_occupants"].sum() if init is not None else 0, e["cumulative_exited"].max()))
        remaining = n_people - e["cumulative_exited"].to_numpy()
        sid = "d1__experimental_drill"
        for t_, r_, x_ in zip(e["time_s"], remaining, e["cumulative_exited"]):
            out["curves"].append({"scenario_id": sid, "source": "dataset_1", "time": t_, "time_unit": "s",
                                  "remaining": r_, "evacuated": x_})
        out["summary"].append({"source": "dataset_1", "scenario_id": sid, "experiment": "real_drill",
                               "parameter": "experimental_drill", "temperature_band": "", "run": "", "time_unit": "s",
                               "relative_path": str(ev_files[0].relative_to(D1)),
                               **curve_metrics(e["time_s"].to_numpy(), remaining, e["cumulative_exited"].to_numpy(), n_people)})
        notes.append(f"التجربة الحقيقية: n_people={n_people} (مجموع initial_occupants="
                     f"{int(init['initial_occupants'].sum()) if init is not None else 'n/a'}, أقصى cumulative_exited={int(e['cumulative_exited'].max())})")
    return out, (init if ev_files else None)


# ----------------------------------------------------------------------------- Mendeley
def process_mendeley(say, notes, keep_agents):
    out = {"curves": [], "summary": [], "agents": [], "agents_summary": []}
    bad, violations = [], 0
    files = sorted(D2.rglob("*.csv"))
    for f in files:
        parts = list(f.relative_to(D2).parts)
        if parts[0].lower() == "simulation_dataset":
            parts = parts[1:]
        experiment = parts[0] if len(parts) > 1 else ""
        dirs = parts[1:-1]
        is_temp = lambda d: any(ch in d for ch in "℃≤≥")
        temp = next((temp_label(d) for d in dirs if is_temp(d)), "")
        parameter = "/".join(d for d in dirs if not is_temp(d))
        stem = f.stem.lower()
        m = re.search(r"(\d+)$", stem)
        run = m.group(1) if m else ""

        if stem.startswith("total_data"):
            df = pd.read_csv(f)
            if not set(D2_CURVE_COLS) <= set(df.columns):
                bad.append(f"{f.name}: أعمدة ناقصة {sorted(set(D2_CURVE_COLS) - set(df.columns))}")
                continue
            sid = "d2__" + ascii_id(experiment, parameter.replace("/", "-"), temp, f"run{run}" if run else stem)
            n_people = int(df["total_agents"].iloc[0] + df["evacuated_agents"].iloc[0])
            if not (df["total_agents"] + df["evacuated_agents"] == n_people).all():
                violations += 1
            for c in D2_EXTRA_COLS:
                if c not in df.columns:
                    df[c] = np.nan
            cur = pd.DataFrame({"scenario_id": sid, "source": "dataset_2", "time": df["step"], "time_unit": "step",
                                "remaining": df["total_agents"], "evacuated": df["evacuated_agents"],
                                "normal_agents": df["normal_agents"], "pushed_agents": df["pushed_agents"],
                                "stampede_agents": df["stampede_agents"]})
            out["curves"].append(cur)
            out["summary"].append({"source": "dataset_2", "scenario_id": sid, "experiment": experiment,
                                   "parameter": parameter, "temperature_band": temp, "run": run, "time_unit": "step",
                                   "relative_path": str(f.relative_to(D2)),
                                   **curve_metrics(df["step"].to_numpy(), df["total_agents"].to_numpy(),
                                                   df["evacuated_agents"].to_numpy(), n_people),
                                   "max_pushed_agents": df["pushed_agents"].max(),
                                   "max_stampede_agents": df["stampede_agents"].max()})
        elif stem.startswith("details_data"):
            df = pd.read_csv(f)
            if not set(D2_AGENT_COLS) <= set(df.columns):
                bad.append(f"{f.name}: أعمدة ناقصة {sorted(set(D2_AGENT_COLS) - set(df.columns))}")
                continue
            sid = "d2__" + ascii_id(experiment, parameter.replace("/", "-"), temp, "details")
            emo = df["emotion"].value_counts(normalize=True)
            out["agents_summary"].append({
                "scenario_id": sid, "experiment": experiment, "parameter": parameter, "temperature_band": temp,
                "n_agents": df["agent_id"].nunique(), "n_steps": df["step"].nunique(),
                "mean_speed": round(df["speed"].mean(), 4), "share_fallen_rows": round((df["state"] == "fallen").mean(), 4),
                **{f"share_{k}": round(float(emo.get(k, 0)), 4) for k in ("calm", "nervous", "panicky")}})
            if keep_agents:
                out["agents"].append(df[D2_AGENT_COLS + [c for c in df.columns if c not in D2_AGENT_COLS]]
                                     .assign(scenario_id=sid).pipe(lambda d: d[["scenario_id"] + [c for c in d.columns if c != "scenario_id"]]))
        else:
            bad.append(f"{f.relative_to(D2)}: نوع ملف غير معروف")

    notes.append(f"dataset_2: {len(out['summary'])} تشغيلة total_data، {len(out['agents_summary'])} ملف details"
                 + (f" | مشاكل: {len(bad)}" if bad else ""))
    notes.append(f"dataset_2: تشغيلات total_agents + evacuated_agents مش ثابت (الافتراض ده غلط فيها): {violations}")
    for b in bad[:10]:
        notes.append("   ⚠ " + b)
    return out


# ----------------------------------------------------------------------------- dictionary
DICTIONARY = """# data_dictionary — emergency_scenarios (auto-generated by merge_emergency.py)

## الافتراضات
- `dataset_2`: `total_agents` = عدد الأشخاص اللي لسه جوه (بيقل لما حد يخرج)، و `n_people = total_agents + evacuated_agents` في أول Step.
- `dataset_2`: وحدة الزمن `step` (مفيش وصف لمدتها بالثواني في الملفات) — `time_unit = "step"`.
- `pushed_agents` / `stampede_agents`: بنستخدم أقصى قيمة على مدار الـ Steps (`max_pushed_agents` / `max_stampede_agents`)، وممكن تكون قيم تراكمية.
- التجربة الحقيقية (`experimental_drill`): `n_people` = مجموع `initial_occupants` (أو أقصى `cumulative_exited` لو أكبر)، و `remaining = n_people - cumulative_exited`.
- `dataset_1` (Pathfinder): الزمن بالثواني. الأدوار بالمتر (ارتفاع الدور). `total_usage` = مجموع `Time Step Usage` على كل الـ Steps.
- مفيش في أي من المصدرين بيانات عن النار أو الدخان: دي بتفضل Synthetic في الـ Simulation.

## scenario_summary.csv
| العمود | المعنى |
|---|---|
| source | dataset_1 (Pathfinder) / dataset_2 (Mendeley) |
| scenario_id | معرّف فريد، بيربط الجداول ببعض |
| experiment | نوع التجربة (Exit_Capacity, Exit_Layout, Exit_Obstacles, Initial_Scenario, Pedestrian_Distribution, Real-World Case / pathfinder_simulation / real_drill) |
| parameter | قيمة المعامل (مثلًا 1 / 2 / 0113 / With_Obstacles / اسم سيناريو Pathfinder) |
| temperature_band | le_15C / 15C_to_28C / ge_28C (dataset_2 فقط) |
| run | رقم التشغيلة (dataset_2) |
| time_unit | s أو step |
| n_people | عدد الأشخاص في البداية |
| last_time | آخر زمن مسجل |
| evacuated_final / pct_evacuated | اللي خرجوا في الآخر ونسبتهم |
| completed | هل الكل خرج (remaining = 0 في الآخر) |
| t50 / t90 / t_complete | أول زمن خرج فيه 50% / 90% / الكل (فاضي لو محصلش) |
| max_pushed_agents / max_stampede_agents | dataset_2 فقط |
| relative_path | الملف الأصلي جوه الـ Dataset |

## evacuation_curves.csv
`scenario_id, source, time, time_unit, remaining, evacuated` (+ `normal_agents, pushed_agents, stampede_agents` في dataset_2)

## agent_details.csv (dataset_2)
`scenario_id, step, agent_id, pos_x, pos_y, speed, state (normal/fallen), emotion_value (-1..1), emotion (calm/nervous/panicky)` + أي أعمدة تانية في الملف الأصلي.

## pathfinder_*.csv (dataset_1)
- `pathfinder_floor_occupancy`: `scenario_id, time_s, floor_m, occupants`
- `pathfinder_rooms_summary`: `scenario_id, floor_m, room, initial_occupants, max_occupants`
- `pathfinder_doors_summary`: `scenario_id, floor_m, element, type (door/exit), width_m, total_usage, max_usage_in_step`
"""


# ----------------------------------------------------------------------------- main
def main(dry_run, skip_agents):
    if OUT.exists() and any(OUT.iterdir()) and not dry_run:
        raise SystemExit(f"{OUT} موجود وفيه ملفات. غيّري الاسم أو امسحيه بنفسك قبل ما تعيدي.")
    for d in (D1, D2):
        if not d.exists():
            raise SystemExit(f"مش لاقي {d.resolve()}")

    notes = []
    print("== dataset_1 (Pathfinder) ==")
    pf, init = process_pathfinder(print, notes)
    print("\n== dataset_2 (Mendeley) ==")
    md = process_mendeley(print, notes, keep_agents=not skip_agents)

    curves = pd.concat([pd.DataFrame(pf["curves"])] + md["curves"], ignore_index=True)
    summary = pd.DataFrame(pf["summary"] + md["summary"])
    summary["completed"] = summary["completed"].astype(int)
    for c in ("max_pushed_agents", "max_stampede_agents"):
        if c not in summary:
            summary[c] = np.nan
    group_cols = ["source", "experiment", "parameter", "temperature_band"]
    groups = (summary.groupby(group_cols, dropna=False)
              .agg(n_runs=("scenario_id", "count"), n_people_mean=("n_people", "mean"),
                   completed_share=("completed", "mean"), t_complete_mean=("t_complete", "mean"),
                   t_complete_std=("t_complete", "std"), t50_mean=("t50", "mean"), t90_mean=("t90", "mean"),
                   max_stampede_mean=("max_stampede_agents", "mean"), max_pushed_mean=("max_pushed_agents", "mean"),
                   time_unit=("time_unit", "first")).reset_index().round(3))

    tables = {
        "scenario_summary.csv": summary,
        "scenario_group_summary.csv": groups,
        "evacuation_curves.csv": curves,
        "agent_details_summary.csv": pd.DataFrame(md["agents_summary"]),
        "pathfinder_floor_occupancy.csv": pd.DataFrame(pf["floors"]),
        "pathfinder_rooms_summary.csv": pd.DataFrame(pf["rooms"]),
        "pathfinder_doors_summary.csv": pd.DataFrame(pf["doors"]),
    }
    if md["agents"]:
        tables["agent_details.csv"] = pd.concat(md["agents"], ignore_index=True)
    if init is not None:
        tables["experimental_drill_initial_occupants_by_floor.csv"] = init

    print("\n" + "=" * 90 + "\nملخص")
    for n in notes:
        print(" -", n)
    print(f"\nscenario_summary: {len(summary)} سيناريو | per source: { {k: int(v) for k, v in summary['source'].value_counts().items()} }")
    print(f"scenario_group_summary: {len(groups)} مجموعة")
    comp = summary.groupby("source")["completed"].mean().round(3).to_dict()
    print(f"نسبة التشغيلات اللي الكل فيها خرج (completed): {comp}")
    print("\nأحجام الجداول:")
    for name, df in tables.items():
        print(f"   {name:52s} {len(df):>9,d} صف × {df.shape[1]} عمود")

    if dry_run:
        print("\n[DRY RUN] مفيش ملفات اتكتبت.")
        return
    OUT.mkdir(parents=True, exist_ok=True)
    for name, df in tables.items():
        df.to_csv(OUT / name, index=False, encoding="utf-8-sig")
    (OUT / "data_dictionary.md").write_text(DICTIONARY, encoding="utf-8")
    print(f"\nتم. الناتج في {OUT}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--skip-agents", action="store_true", help="من غير agent_details.csv")
    a = ap.parse_args()
    main(a.dry_run, a.skip_agents)
