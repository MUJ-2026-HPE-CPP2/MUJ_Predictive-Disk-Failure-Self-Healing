"""Step 2: labels, censoring times and per-drive temporal features, built in
batches of whole drives so memory stays bounded. Windows are in *rows* of a
drive's history (≈ days; Backblaze gaps make some windows span more days, so
slopes divide by the real number of days elapsed)."""
import os

import polars as pl

from .ingest import SMART_IDS

TEMPORAL = [5, 187, 188, 193, 197, 198, 199, 241, 242]
WINDOWS = [7, 14, 30, 60]
META = ["drive_id", "date", "model", "h1000", "failure", "fail_date", "last_date",
        "first_date", "t", "event", "label30", "split", "w", "family"]


def drive_table(cfg):
    out = cfg.p("drives.parquet")
    if os.path.exists(out):
        return pl.read_parquet(out)
    lf = pl.scan_parquet(cfg.p("daily", "*.parquet"))
    d = lf.group_by("drive_id").agg(
        pl.col("date").min().alias("first_date"),
        pl.col("date").max().alias("last_date"),
        pl.col("date").filter(pl.col("failure") == 1).min().alias("fail_date"),
        pl.col("model").first(), pl.col("is_ssd").max(), pl.col("h1000").first(),
    ).collect()
    # model family: big models keep their own name, the rest pool by vendor prefix
    counts = d.group_by("model").len()
    big = set(counts.filter(pl.col("len") >= (50 if cfg.smoke else 2000))["model"].to_list())
    d = d.with_columns(pl.when(pl.col("model").is_in(list(big))).then(pl.col("model"))
                       .otherwise(pl.lit("other_") + pl.col("model").str.slice(0, 2)).alias("family"))
    d.write_parquet(out)
    return d


def _temporal(df):
    """Every expression has at most ONE .over() at its outermost level (nested
    window expressions are rejected by newer polars). Helper columns are
    built first in separate with_columns stages, then dropped."""
    by = "drive_id"
    date = pl.col("date")
    # stage 1: per-drive helpers (first date, increase flags, first-nonzero date)
    h = [(date - date.first()).dt.total_days().over(by).alias("_days0")]
    for i in TEMPORAL:
        x = pl.col(f"smart_{i}_raw")
        h += [(x.diff() > 0).cast(pl.Int16).fill_null(0).over(by).alias(f"_inc{i}"),
              (x - x.first()).over(by).alias(f"_d0_{i}"),
              pl.when(x > 0).then(date).otherwise(None).cum_min().forward_fill().over(by).alias(f"_fnz{i}")]
    df = df.with_columns(h)
    # stage 2: windowed features, each a single window expression
    ex = []
    for w in WINDOWS:
        ex.append((date - date.shift(w)).dt.total_days().over(by).alias(f"_dd{w}"))
    for i in TEMPORAL:
        x = pl.col(f"smart_{i}_raw")
        for w in WINDOWS:
            ex += [(x - x.shift(w)).over(by).alias(f"_dl{i}_{w}"),
                   pl.col(f"_inc{i}").rolling_sum(w, min_samples=1).over(by).alias(f"s{i}_ninc{w}")]
        ex.append(x.rolling_max(30, min_samples=1).over(by).alias(f"s{i}_max30"))
    df = df.with_columns(ex)
    # stage 3: plain (non-window) arithmetic
    fin = []
    for i in TEMPORAL:
        for w in WINDOWS:
            delta = pl.col(f"_dl{i}_{w}").fill_null(pl.col(f"_d0_{i}"))
            days = pl.col(f"_dd{w}").fill_null(pl.col("_days0")).clip(lower_bound=1)
            fin += [delta.alias(f"s{i}_d{w}"), (delta / days).alias(f"s{i}_slope{w}")]
        fin.append((date - pl.col(f"_fnz{i}")).dt.total_days().fill_null(-1).alias(f"s{i}_dsfn"))
    fin += [
        (pl.col("smart_9_raw") / 24.0).alias("age_days"),
        (date - pl.col("first_date")).dt.total_days().alias("days_observed"),
        (pl.col("smart_5_raw").fill_null(0) + pl.col("smart_197_raw").fill_null(0)
         + pl.col("smart_198_raw").fill_null(0) > 0).cast(pl.Int8).alias("smart_rule"),
    ]
    df = df.with_columns(fin)
    return df.drop([c for c in df.columns if c.startswith("_")])


def build(cfg, drives):
    """Writes train/val/test parquet per bucket. Train rows are sampled: every
    row within near_fail_days of a failure + ~1/neg_every of the rest, with
    weight w restoring the original mix."""
    dirs = {s: cfg.p("feat", s) for s in ("train", "val", "test")}
    for d in dirs.values():
        os.makedirs(d, exist_ok=True)
    nb = cfg.n_buckets
    dmeta = drives.select("drive_id", "first_date", "last_date", "fail_date", "family")
    for b in range(nb):
        if all(os.path.exists(os.path.join(dirs[s], f"b{b:03d}.parquet")) for s in dirs):
            continue
        df = (pl.scan_parquet(cfg.p("daily", "*.parquet"))
              .filter(pl.col("h1000") % nb == b).collect()
              .join(dmeta, on="drive_id", how="left")
              .sort(["drive_id", "date"]))
        df = df.filter(pl.col("fail_date").is_null() | (pl.col("date") <= pl.col("fail_date")))
        df = _temporal(df)
        dtf = (pl.col("fail_date") - pl.col("date")).dt.total_days()
        tcens = (pl.col("last_date") - pl.col("date")).dt.total_days()
        df = df.with_columns(
            pl.col("fail_date").is_not_null().cast(pl.Int8).alias("event"),
            pl.when(pl.col("fail_date").is_not_null()).then(dtf).otherwise(tcens).alias("t"),
            (dtf.fill_null(10**6) <= cfg.horizon).cast(pl.Int8).alias("label30"),
            pl.when(pl.col("date") <= cfg.train_last).then(pl.lit("train"))
            .when(pl.col("date").is_between(cfg.val_start, cfg.val_end)).then(pl.lit("val"))
            .when(pl.col("date").is_between(cfg.test_start, cfg.test_end)).then(pl.lit("test"))
            .otherwise(None).alias("split"))
        near = dtf.fill_null(10**6) <= cfg.near_fail_days
        keep = ((pl.col("date").dt.ordinal_day() + pl.col("h1000")) % cfg.neg_every == 0)
        df = df.with_columns(pl.when(near).then(1.0).otherwise(float(cfg.neg_every)).cast(pl.Float32).alias("w"))
        f32 = [c for c, t in df.schema.items() if t in (pl.Float64,) and c not in META]
        df = df.with_columns([pl.col(c).cast(pl.Float32) for c in f32])
        for s in dirs:
            part = df.filter(pl.col("split") == s)
            if s == "train":
                part = part.filter(near | keep)
            else:
                part = part.with_columns(pl.lit(1.0, dtype=pl.Float32).alias("w"))
            dest = os.path.join(dirs[s], f"b{b:03d}.parquet")
            part.write_parquet(dest + ".tmp", compression="zstd")
            os.replace(dest + ".tmp", dest)
        print(f"bucket {b+1}/{nb}: {df.height} rows", flush=True)
        del df, part
    return dirs



def load(cfg, split, extra=None, columns=None):
    df = pl.read_parquet(cfg.p("feat", split, "*.parquet"), columns=columns)
    if extra is not None and os.path.exists(extra.format(split=split)):
        df = df.join(pl.read_parquet(extra.format(split=split)), on=["drive_id", "date"], how="left")
    return df


def model_cols(df):
    return [c for c in df.columns if c not in META and c != "smart_rule"]
