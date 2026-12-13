"""Step 2 audit of the raw NHANES + linked mortality files.

Run from the repo root:  python src/audit_raw.py
Writes the same text it prints to reports/audit_report.txt so it can be committed
(the report contains only counts and column names, never participant-level data).
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

RAW = Path("data/raw")
REPORT = Path("reports/audit_report.txt")

CYCLES = {  # folder year -> (file suffix, label)
    1999: ("", "1999-2000"), 2001: ("_B", "2001-2002"), 2003: ("_C", "2003-2004"),
    2005: ("_D", "2005-2006"), 2007: ("_E", "2007-2008"), 2009: ("_F", "2009-2010"),
    2011: ("_G", "2011-2012"), 2013: ("_H", "2013-2014"), 2015: ("_I", "2015-2016"),
    2017: ("_J", "2017-2018"),
}

# Variables we expect to need. Missing ones are reported per cycle, not assumed.
EXPECTED = {
    "DEMO": ["SEQN", "RIDAGEYR", "RIAGENDR", "RIDRETH1", "INDFMPIR", "DMDEDUC2",
             "SDMVPSU", "SDMVSTRA", "WTINT2YR", "WTMEC2YR"],
    "RXQ_RX": ["SEQN", "RXDUSE", "RXDDRGID", "RXDDRUG", "RXDDAYS"],
    "MCQ": ["SEQN", "MCQ160B", "MCQ160C", "MCQ160D", "MCQ160E", "MCQ160F"],
}

# Public-use linked mortality layout (1-based, inclusive), as used in published R code.
# Converted to 0-based half-open for pandas.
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


def audit_inventory() -> None:
    out("== 1. FILE INVENTORY ==")
    files = [p for p in RAW.rglob("*") if p.is_file() and p.name != "manifest.csv"]
    empty = [p for p in files if p.stat().st_size == 0]
    out(f"files on disk: {len(files)} (expected 10 cycles x 13 + 1 = 131 incl. mortality + drug file)")
    out(f"zero-byte files: {len(empty)} {[str(p) for p in empty]}")


def audit_columns() -> None:
    out("\n== 2. EXPECTED VARIABLES PER CYCLE (missing ones listed) ==")
    for year, (suffix, label) in CYCLES.items():
        for base, wanted in EXPECTED.items():
            path = nhanes_path(label, f"{base}{suffix}")
            if not path.exists():
                out(f"{label} {base}: FILE NOT FOUND ({path})")
                continue
            df = read_xpt(path)
            missing = [c for c in wanted if c not in df.columns]
            out(f"{label} {base:7s} rows={len(df):6d} cols={df.shape[1]:3d} missing={missing or 'none'}")
        # Full RXQ_RX column list for the first and last cycle, to spot renamed variables.
        if year in (1999, 2017):
            cols = list(read_xpt(nhanes_path(label, f"RXQ_RX{suffix}")).columns)
            out(f"   RXQ_RX columns {label}: {cols}")


def audit_drug_dictionary() -> None:
    out("\n== 3. DRUG DICTIONARY (RXQ_DRUG) ==")
    df = read_xpt(RAW / "nhanes" / "shared" / "RXQ_DRUG.xpt")
    out(f"rows={len(df)} columns={list(df.columns)}")
    name_col = "RXDDRUG"
    hits = df[df[name_col].astype(str).str.contains("STATIN", case=False, na=False)]
    out(f"rows whose name contains 'STATIN' in {name_col}: {len(hits)}")
    out(f"first few names: {hits[name_col].astype(str).str.strip().head(8).tolist()}")


def audit_mortality() -> None:
    out("\n== 4. LINKED MORTALITY FILES (layout sanity check) ==")
    names = list(MORT_COLSPECS)
    specs = list(MORT_COLSPECS.values())
    for year, (_, label) in CYCLES.items():
        path = RAW / "mortality" / f"NHANES_{year}_{year + 1}_MORT_2019_PUBLIC.dat"
        if not path.exists():
            out(f"{label}: FILE NOT FOUND")
            continue
        m = pd.read_fwf(path, colspecs=specs, names=names, na_values=["."], header=None)
        elig = m[m["ELIGSTAT"] == 1]
        out(f"{label}: rows={len(m):6d} eligible={len(elig):6d} deaths={int((elig['MORTSTAT'] == 1).sum()):5d} "
            f"permth_int min/max={elig['PERMTH_INT'].min()}/{elig['PERMTH_INT'].max()}")
    out("Sanity: MORTSTAT should be 0/1 only, and max follow-up should fall with later cycles "
        "(roughly 240 months for 1999-2000, roughly 24-36 for 2017-2018).")


def main() -> int:
    if not RAW.exists():
        print("data/raw not found: run python src/download_nhanes.py first")
        return 1
    audit_inventory()
    audit_columns()
    audit_drug_dictionary()
    audit_mortality()
    REPORT.parent.mkdir(exist_ok=True)
    REPORT.write_text("\n".join(lines), encoding="utf-8")
    print(f"\nreport written to {REPORT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())