"""
verify_emergency.py  -  READ ONLY   (data_prep_4)

بيفحص data/processed/emergency_scenarios بعد merge_emergency.py:
  - الجداول موجودة وفيها صفوف، والأعمدة الأساسية موجودة
  - scenario_id فريد في scenario_summary، وكل سيناريو ليه منحنى في evacuation_curves (والعكس)
  - في كل منحنى: الزمن بيزيد، evacuated مبيقلش، remaining مبيزيدش، و remaining + evacuated = n_people
  - t50 <= t90 <= t_complete، و pct_evacuated بين 0 و 1، و n_people > 0
  - agent_details (لو موجود): speed >= 0، state/emotion من القيم المعروفة، emotion_value بين -1 و 1، مفيش قيم فاضية
  - جداول Pathfinder: عدد الأشخاص >= 0، وعرض الأبواب > 0

تشغيل من جذر المشروع:   python cv/data_prep_4/verify_emergency.py
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path("data/processed/emergency_scenarios")
TOL = 1                                     # فرق مسموح بيه في remaining + evacuated = n_people
REQUIRED = {
    "scenario_summary.csv": ["source", "scenario_id", "experiment", "parameter", "time_unit", "n_people",
                             "last_time", "evacuated_final", "pct_evacuated", "completed", "t50", "t90", "t_complete"],
    "evacuation_curves.csv": ["scenario_id", "source", "time", "time_unit", "remaining", "evacuated"],
    "scenario_group_summary.csv": ["source", "experiment", "parameter", "n_runs", "completed_share"],
}
OPTIONAL = ["agent_details.csv", "agent_details_summary.csv", "pathfinder_floor_occupancy.csv",
            "pathfinder_rooms_summary.csv", "pathfinder_doors_summary.csv"]


def main():
    problems = []
    if not ROOT.exists():
        sys.exit(f"مش لاقي {ROOT.resolve()}. شغّلي merge_emergency.py الأول.")

    tables = {}
    for name, cols in REQUIRED.items():
        p = ROOT / name
        if not p.exists():
            problems.append(f"{name} مش موجود")
            continue
        df = pd.read_csv(p)
        tables[name] = df
        print(f"{name:34s} {len(df):>9,d} صف")
        if df.empty:
            problems.append(f"{name} فاضي")
        miss = [c for c in cols if c not in df.columns]
        if miss:
            problems.append(f"{name}: أعمدة ناقصة {miss}")
    for name in OPTIONAL:
        if (ROOT / name).exists():
            tables[name] = pd.read_csv(ROOT / name)
            print(f"{name:34s} {len(tables[name]):>9,d} صف")
    if problems:
        print("\n⚠ مشاكل:\n" + "\n".join(" - " + p for p in problems))
        return

    s, c = tables["scenario_summary.csv"], tables["evacuation_curves.csv"]

    # ---- scenario_summary ----
    if s["scenario_id"].duplicated().any():
        problems.append(f"scenario_id مكرر: {s.loc[s['scenario_id'].duplicated(), 'scenario_id'].head(3).tolist()}")
    if (s["n_people"] <= 0).any():
        problems.append("فيه سيناريو n_people <= 0")
    if not s["pct_evacuated"].between(0, 1.0001).all():
        problems.append("pct_evacuated خارج 0..1")
    ordered = s[["t50", "t90", "t_complete"]].dropna(how="any")
    if len(ordered) and not ((ordered["t50"] <= ordered["t90"]) & (ordered["t90"] <= ordered["t_complete"])).all():
        problems.append("ترتيب t50 <= t90 <= t_complete مش متحقق في بعض السيناريوهات")
    print(f"\nسيناريوهات: {len(s)} | completed: {int(s['completed'].sum())} | غير مكتملة: {int((s['completed'] == 0).sum())}")

    # ---- curves ----
    only_s, only_c = set(s["scenario_id"]) - set(c["scenario_id"]), set(c["scenario_id"]) - set(s["scenario_id"])
    if only_s:
        problems.append(f"{len(only_s)} سيناريو في الملخص من غير منحنى، مثال: {sorted(only_s)[:3]}")
    if only_c:
        problems.append(f"{len(only_c)} منحنى من غير سيناريو في الملخص، مثال: {sorted(only_c)[:3]}")
    n_map = s.set_index("scenario_id")["n_people"]
    bad_time = bad_up = bad_down = bad_sum = 0
    for sid, g in c.groupby("scenario_id", sort=False):
        t, rem, ex = g["time"].to_numpy(), g["remaining"].to_numpy(), g["evacuated"].to_numpy()
        bad_time += bool((np.diff(t) <= 0).any())
        bad_up += bool((np.diff(ex) < 0).any())
        bad_down += bool((np.diff(rem) > 0).any())
        if sid in n_map.index:
            bad_sum += bool((np.abs(rem + ex - n_map[sid]) > TOL).any())
    for label, n in [("الزمن مش بيزيد", bad_time), ("evacuated بيقل", bad_up),
                     ("remaining بيزيد", bad_down), ("remaining + evacuated != n_people", bad_sum)]:
        if n:
            problems.append(f"{n} منحنى: {label}")
    if c[["time", "remaining", "evacuated"]].isna().any().any():
        problems.append("evacuation_curves فيها قيم فاضية في time/remaining/evacuated")

    # ---- agents ----
    if "agent_details.csv" in tables:
        a = tables["agent_details.csv"]
        need = ["scenario_id", "step", "agent_id", "speed", "state", "emotion", "emotion_value"]
        if [x for x in need if x not in a.columns]:
            problems.append("agent_details: أعمدة ناقصة")
        else:
            if a[need].isna().any().any():
                problems.append("agent_details فيه قيم فاضية")
            if (a["speed"] < 0).any():
                problems.append("agent_details: speed سالبة")
            if not a["emotion_value"].between(-1, 1).all():
                problems.append("agent_details: emotion_value خارج -1..1")
            for col, ok in (("state", {"normal", "fallen"}), ("emotion", {"calm", "nervous", "panicky"})):
                extra = set(a[col].dropna().unique()) - ok
                if extra:
                    problems.append(f"agent_details: قيم غير معروفة في {col}: {sorted(extra)}")
    if "pathfinder_floor_occupancy.csv" in tables and (tables["pathfinder_floor_occupancy.csv"]["occupants"] < 0).any():
        problems.append("pathfinder_floor_occupancy: occupants سالبة")
    if "pathfinder_doors_summary.csv" in tables:
        d = tables["pathfinder_doors_summary.csv"]
        if (d["width_m"].dropna() <= 0).any():
            problems.append("pathfinder_doors_summary: width_m <= 0")
        print(f"أبواب/مخارج (Pathfinder): {len(d)} صف | بدون عرض: {int(d['width_m'].isna().sum())}")

    print("\n" + ("✅ كله سليم" if not problems else "⚠ مشاكل:\n" + "\n".join(" - " + p for p in problems)))


if __name__ == "__main__":
    main()
