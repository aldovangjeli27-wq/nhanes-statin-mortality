"""Download NHANES 1999-2018 files and NCHS public-use linked mortality files (LMF).

Raw data are never committed to git (data/raw/ is in .gitignore); this script is the
reproducible substitute. It skips files already on disk and writes a manifest
(file, url, bytes, sha256) so a re-run can be compared with an earlier one.

Usage:
    python src/download_nhanes.py --check     # HEAD requests only: does every URL exist?
    python src/download_nhanes.py             # download everything
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import sys
import time
from pathlib import Path

import requests

RAW_DIR = Path("data/raw")

NHANES_URL = "https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/{year}/DataFiles/{name}.xpt"

CYCLES = {
    1999: "", 2001: "_B", 2003: "_C", 2005: "_D", 2007: "_E",
    2009: "_F", 2011: "_G", 2013: "_H", 2015: "_I", 2017: "_J",
}

CORE_FILES = ["DEMO", "RXQ_RX", "BMX", "BPX", "MCQ", "DIQ", "BPQ", "SMQ", "ALQ", "HIQ", "HUQ", "PAQ"]

SINGLETON_FILES = [("RXQ_DRUG", 1988)]

LMF_URL = ("https://ftp.cdc.gov/pub/Health_Statistics/NCHS/datalinkage/"
           "linked_mortality/NHANES_{y0}_{y1}_MORT_2019_PUBLIC.dat")

HEADERS = {"User-Agent": "Mozilla/5.0 (research; nhanes-statin-project)"}


def build_targets() -> list[tuple[str, str, Path]]:
    """Return (label, url, destination) for every file we need."""
    targets = []
    for year, suffix in CYCLES.items():
        for base in CORE_FILES:
            name = f"{base}{suffix}"
            targets.append((name, NHANES_URL.format(year=year, name=name),
                            RAW_DIR / "nhanes" / f"{year}-{year + 1}" / f"{name}.xpt"))
        targets.append((f"LMF_{year}", LMF_URL.format(y0=year, y1=year + 1),
                        RAW_DIR / "mortality" / f"NHANES_{year}_{year + 1}_MORT_2019_PUBLIC.dat"))
    for base, year in SINGLETON_FILES:
        targets.append((base, NHANES_URL.format(year=year, name=base),
                        RAW_DIR / "nhanes" / "shared" / f"{base}.xpt"))
    return targets


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def exists(url: str) -> bool:
    r = requests.head(url, headers=HEADERS, allow_redirects=True, timeout=30)
    return r.status_code == 200


def download(url: str, dest: Path, retries: int = 3) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(1, retries + 1):
        try:
            with requests.get(url, headers=HEADERS, stream=True, timeout=60) as r:
                r.raise_for_status()
                tmp = dest.with_suffix(dest.suffix + ".part")
                with tmp.open("wb") as f:
                    for chunk in r.iter_content(1 << 20):
                        f.write(chunk)
                tmp.rename(dest)
                return
        except requests.RequestException as exc:
            print(f"  attempt {attempt}/{retries} failed: {exc}")
            time.sleep(2 * attempt)
    raise RuntimeError(f"giving up on {url}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="only test that URLs exist")
    args = parser.parse_args()

    targets = build_targets()
    failures, manifest = [], []

    for label, url, dest in targets:
        if args.check:
            ok = exists(url)
            print(f"{'OK  ' if ok else 'MISS'} {label:12s} {url}")
            if not ok:
                failures.append(label)
            continue
        if dest.exists():
            print(f"skip {label} (already on disk)")
        else:
            print(f"get  {label}")
            try:
                download(url, dest)
            except RuntimeError as exc:
                print(f"FAIL {label}: {exc}")
                failures.append(label)
                continue
        manifest.append({"label": label, "url": url, "path": str(dest),
                         "bytes": dest.stat().st_size, "sha256": sha256(dest)})

    if manifest:
        out = RAW_DIR / "manifest.csv"
        with out.open("w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(manifest[0]))
            writer.writeheader()
            writer.writerows(manifest)
        print(f"manifest written to {out}")

    if failures:
        print(f"\n{len(failures)} problem(s): {', '.join(failures)}")
        return 1
    print("\nall files OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())