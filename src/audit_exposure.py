"""Step 2 audit, part 2: can we classify statin exposure consistently across all ten cycles?
 
Run from the repo root:  python src/audit_exposure.py
Writes reports/exposure_audit.txt (aggregate counts only, no participant-level data).
 
Deliberately looks at EXPOSURE ONLY. Outcomes are not examined by exposure group here,
so the analysis plan (Step 3) is still written before any outcome result is seen.
"""
from __future__ import annotations
 
import sys
from pathlib import Path
 
import pandas as pd
 
RAW = Path("data/raw")
REPORT = Path("reports/exposure_audit.txt")
 
CYCLES = {
    1999: ("", "1999-2000"), 2001: ("_B", "2001-2002"), 2003: ("_C", "2003-2004"),
    2005: ("_D", "2005-2006"), 2007: ("_E", "2007-2008"), 2009: ("_F", "2009-2010"),
    2011: ("_G", "2011-2012"), 2013: ("_H", "2013-2014"), 2015: ("_I", "2015-2016"),
    2017: ("_J", "2017-2018"),
}
 
# CDC documentation: RXD030 = RXDUSE, RXD260 = RXDDAYS, RXD295 = RXDCOUNT, RXQ250 = RXQSEEN;
# RXD240B holds the standard generic ingredient name in 1999-2002.
OLD_TO_NEW = {"RXD030": "RXDUSE", "RXD260": "RXDDAYS", "RXD240B": "RXDDRUG",
              "RXD295": "RXDCOUNT", "RXQ250": "RXQSEEN"}
STATIN_STEMS = ["ATORVASTATIN", "SIMVASTATIN", "ROSUVASTATIN", "PRAVASTATIN",
                "LOVASTATIN", "FLUVASTATIN", "PITAVASTATIN", "CERIVASTATIN"]
DURATION_SPECIAL = {77777, 99999, 999999}  # refused / don't know codes seen in 1999-2002 docs
 
MORT_COLSPECS = {
    "SEQN": (0, 6), "ELIGSTAT": (14, 15), "MORTSTAT": (15, 16), "UCOD_LEADING": (16, 19),
    "DIABETES": (19, 20), "HYPERTEN": (20, 21), "PERMTH_INT": (42, 45), "PERMTH_EXM": (45, 48),
}
 
lines: list[str] = []
 
 
def out(text: str = "") -> None:
    print(text)
    lines.append(text)
 
 
def read_xpt(path: Path) -> pd.DataFrame:
    return pd.read_sas(path, format="xport", encoding="latin-1")
 
 
def nhanes_path(label: str, name: str) -> Path:
    return RAW / "nhanes" / label / f"{name}.xpt"
 
 
def clean_id(s: pd.Series) -> pd.Series:
    return s.astype(str).str.strip()
 
 
def load_statin_ids() -> set[str]:
    out("== A. STATIN DEFINITION FROM THE DRUG DICTIONARY ==")
    d = read_xpt(RAW / "nhanes" / "shared" / "RXQ_DRUG.xpt")
    d["RXDDRGID"] = clean_id(d["RXDDRGID"])
    d["RXDDRUG"] = d["RXDDRUG"].astype(str).str.upper()
    cat_cols = [c for c in d.columns if c.startswith(("RXDDCN", "RXDICN"))]
    cat_hit = pd.Series(False, index=d.index)
    cat_names: set[str] = set()
    for c in cat_cols:
        s = d[c].astype(str).str.upper()
        m = s.str.contains("HMG", na=False)
        cat_hit |= m
        cat_names |= set(d.loc[m, c].astype(str).str.strip())
    name_hit = d["RXDDRUG"].str.contains("|".join(STATIN_STEMS), na=False)
    out(f"category-name columns searched: {len(cat_cols)}")
    out(f"category names containing 'HMG': {sorted(cat_names)}")
    out(f"drugs flagged by category: {int(cat_hit.sum())}; by name stem: {int(name_hit.sum())}; "
        f"either: {int((cat_hit | name_hit).sum())}")
    only_cat = d.loc[cat_hit & ~name_hit, "RXDDRUG"].head(10).tolist()
    only_name = d.loc[name_hit & ~cat_hit, "RXDDRUG"].head(10).tolist()
    out(f"flagged by category but NOT by name (first 10): {only_cat}")
    out(f"flagged by name but NOT by category (first 10): {only_name}")
    return set(d.loc[cat_hit | name_hit, "RXDDRGID"])
 
 
def harmonize_rx(df: pd.DataFrame) -> pd.DataFrame:
    df = df.rename(columns={k: v for k, v in OLD_TO_NEW.items() if k in df.columns})
    for col in ["RXDUSE", "RXDDRGID", "RXDDRUG", "RXDDAYS"]:
        if col not in df.columns:
            df[col] = pd.NA
    df["SEQN"] = df["SEQN"].astype(int)
    df["RXDDRGID"] = clean_id(df["RXDDRGID"])
    return df[["SEQN", "RXDUSE", "RXDDRGID", "RXDDRUG", "RXDDAYS"]]
 
 
def audit_exposure(statin_ids: set[str]) -> None:
    out("\n== B. EXPOSURE CLASSIFICATION PER CYCLE (adults 40-75) ==")
    for year, (suffix, label) in CYCLES.items():
        demo = read_xpt(nhanes_path(label, f"DEMO{suffix}"))
        weights = [w for w in ("WTINT4YR", "WTMEC4YR", "WTINT2YR", "WTMEC2YR") if w in demo.columns]
        demo = demo[["SEQN", "RIDAGEYR"]].astype({"SEQN": int})
        rx = harmonize_rx(read_xpt(nhanes_path(label, f"RXQ_RX{suffix}")))
        out(f"\n{label}: weights in DEMO: {weights}; RXQ_RX rows={len(rx)}, "
            f"unique SEQN={rx['SEQN'].nunique()}, RXDUSE counts={rx['RXDUSE'].value_counts(dropna=False).to_dict()}")
 
        used = rx[rx["RXDUSE"] == 1]
        statin_seqn = set(used.loc[used["RXDDRGID"].isin(statin_ids), "SEQN"])
        any_use = set(used["SEQN"])
        explicit_no = set(rx.loc[rx["RXDUSE"] == 2, "SEQN"]) - any_use
        in_dict = used["RXDDRGID"].isin(statin_ids) | ~used["RXDDRGID"].isin(["nan", "<NA>", ""])
        out(f"   used-drug rows with no usable drug ID: {int((~in_dict).sum())} of {len(used)}")
 
        age = demo[(demo["RIDAGEYR"] >= 40) & (demo["RIDAGEYR"] <= 75)]
        ids = set(age["SEQN"])
        n_statin = len(ids & statin_seqn)
        n_other = len((ids & any_use) - statin_seqn)
        n_no = len(ids & explicit_no)
        n_unknown = len(ids) - n_statin - n_other - n_no
        out(f"   age 40-75: n={len(ids)} | statin users={n_statin} | other Rx users={n_other} | "
            f"explicit no Rx={n_no} | cannot classify={n_unknown}")
 
        stat_rows = used[used["RXDDRGID"].isin(statin_ids)]
        days = pd.to_numeric(stat_rows["RXDDAYS"], errors="coerce")
        bad = int(days.isna().sum() + days.isin(DURATION_SPECIAL).sum())
        out(f"   statin rows={len(stat_rows)}, duration missing/refused/don't know={bad}, "
            f"median days (valid)={days[~days.isin(DURATION_SPECIAL)].median()}")
 
 
def audit_mortality_codes() -> None:
    out("\n== C. MORTALITY CODES (pooled, all eligible adults) ==")
    names, specs = list(MORT_COLSPECS), list(MORT_COLSPECS.values())
    frames = []
    for year in CYCLES:
        path = RAW / "mortality" / f"NHANES_{year}_{year + 1}_MORT_2019_PUBLIC.dat"
        frames.append(pd.read_fwf(path, colspecs=specs, names=names, na_values=["."], header=None))
    m = pd.concat(frames)
    elig = m[m["ELIGSTAT"] == 1]
    out(f"MORTSTAT values among eligible: {elig['MORTSTAT'].value_counts(dropna=False).to_dict()}")
    deaths = elig[elig["MORTSTAT"] == 1]
    out(f"UCOD_LEADING among deaths: {deaths['UCOD_LEADING'].value_counts(dropna=False).sort_index().to_dict()}")
 
 
def main() -> int:
    if not RAW.exists():
        print("data/raw not found: run python src/download_nhanes.py first")
        return 1
    statin_ids = load_statin_ids()
    audit_exposure(statin_ids)
    audit_mortality_codes()
    REPORT.parent.mkdir(exist_ok=True)
    REPORT.write_text("\n".join(lines), encoding="utf-8")
    print(f"\nreport written to {REPORT}")
    return 0
 
 
if __name__ == "__main__":
    sys.exit(main())
 