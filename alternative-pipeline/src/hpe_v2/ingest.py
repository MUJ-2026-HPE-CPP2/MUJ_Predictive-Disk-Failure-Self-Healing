"""Step 1: download the two quarterly zips and turn daily CSVs into monthly
parquet files that keep only the SMART columns we use."""
import glob
import os
import re
import shutil
import subprocess
import zipfile

import polars as pl

SMART_IDS = [5, 7, 9, 187, 188, 193, 194, 196, 197, 198, 199, 241, 242]
SMART_COLS = [f"smart_{i}_{k}" for i in SMART_IDS for k in ("raw", "normalized")]
BASE_COLS = ["date", "serial_number", "model", "capacity_bytes", "failure"]
# Backblaze has no HDD/SSD column; this name pattern is a heuristic.
SSD_RE = r"(?i)(SSD|^CT\d|^MZ|MTFD|Micron|SSDSC|DELLBOSS|SA400|SA510|^WDS|Seagate BarraCuda 120|ZA\d{3,})"


def download(cfg):
    paths = []
    for q in cfg.quarters:
        url = f"{cfg.base_url}/data_{q}.zip"
        dest = os.path.join(cfg.raw, f"data_{q}.zip")
        if not os.path.exists(dest + ".ok"):
            subprocess.run(["curl", "-L", "--fail", "--retry", "5", "-o", dest, url], check=True)
            zipfile.ZipFile(dest).testzip()
            open(dest + ".ok", "w").close()
        paths.append(dest)
    return paths


def extract_month(cfg, zips, month):
    """Unzip only one month's daily CSVs to local disk."""
    out = os.path.join(cfg.raw, "csv")
    os.makedirs(out, exist_ok=True)
    for z in zips:
        names = [n for n in zipfile.ZipFile(z).namelist()
                 if "__MACOSX" not in n and re.search(rf"{month}-\d{{2}}\.csv$", n)]
        if names:
            subprocess.run(["unzip", "-q", "-o", z, *names, "-d", out], check=True)
    files = [f for f in glob.glob(os.path.join(out, "**", f"{month}-*.csv"), recursive=True)
             if "__MACOSX" not in f]
    return sorted(files, key=os.path.basename)


def _read_day(path, cfg):
    with open(path) as fh:
        header = fh.readline().strip().split(",")
    cols = [c for c in BASE_COLS + SMART_COLS if c in header]
    df = pl.read_csv(path, columns=cols, infer_schema=False)
    for c in BASE_COLS + SMART_COLS:
        if c not in df.columns:
            df = df.with_columns(pl.lit(None, dtype=pl.Utf8).alias(c))
    df = df.select(
        pl.col("date").str.to_date("%Y-%m-%d"),
        (pl.col("model").str.strip_chars() + "|" + pl.col("serial_number").str.strip_chars()).alias("drive_id"),
        pl.col("model").str.strip_chars(),
        pl.col("capacity_bytes").cast(pl.Float64, strict=False),
        pl.col("failure").cast(pl.Int8, strict=False).fill_null(0),
        *[pl.col(c).cast(pl.Float32, strict=False) for c in SMART_COLS],
    )
    df = df.with_columns(
        (pl.col("drive_id").hash(seed=7) % 1000).cast(pl.UInt16).alias("h1000"),
        pl.col("model").str.contains(SSD_RE).cast(pl.Int8).alias("is_ssd"),
    )
    if cfg.smoke:
        df = df.filter(pl.col("h1000") < cfg.smoke_keep_per_mille)
    return df


def missing_months(cfg):
    return [m for m in cfg.months if not os.path.exists(cfg.p("daily", f"{m}.parquet"))]


def write_month(cfg, month, files):
    os.makedirs(cfg.p("daily"), exist_ok=True)
    dest = cfg.p("daily", f"{month}.parquet")
    df = pl.concat([_read_day(f, cfg) for f in files], how="vertical_relaxed")
    tmp = os.path.join(cfg.raw, f"{month}.parquet.tmp")   # write locally, then copy to Drive
    df.write_parquet(tmp, compression="zstd")
    shutil.copyfile(tmp, dest + ".tmp"); os.replace(dest + ".tmp", dest); os.remove(tmp)
    print(month, df.height, "rows", flush=True)


def ingest_backblaze(cfg):
    todo = missing_months(cfg)
    if not todo:
        print("ingest: all months already on disk, skipping download", flush=True)
        return
    zips = download(cfg)
    for m in todo:
        files = extract_month(cfg, zips, m)
        write_month(cfg, m, files)
        for f in files:   # free local disk
            os.remove(f)


def ingest_dir(cfg, csv_dir):
    files = sorted(glob.glob(os.path.join(csv_dir, "*.csv")))
    for m in missing_months(cfg):
        fm = [f for f in files if os.path.basename(f).startswith(m)]
        if fm:
            write_month(cfg, m, fm)
