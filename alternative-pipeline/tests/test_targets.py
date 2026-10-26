"""Leak-fix tests (2026-10-26): survival targets and train sampling may only use
failures up to cfg.surv_bound[split]. Synthetic frame, no Drive needed."""
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
import polars as pl
import pytest

from hpe_v2.config import Cfg
from hpe_v2 import features as F

B_TRAIN = dt.date(2026, 4, 15)
B_VAL = dt.date(2026, 6, 9)
D = dt.date


@pytest.fixture(scope="module")
def cfg(tmp_path_factory):
    return Cfg(root=str(tmp_path_factory.mktemp("root")), local_root=str(tmp_path_factory.mktemp("local")))


# drive_id -> (fail_date, last_date)
DRIVES = {
    "fail_0301": (D(2026, 3, 1), D(2026, 3, 1)),     # fails inside train
    "fail_0410": (D(2026, 4, 10), D(2026, 4, 10)),   # fails in the purge gap, before B
    "fail_0415": (D(2026, 4, 15), D(2026, 4, 15)),   # fails exactly on B
    "fail_0416": (D(2026, 4, 16), D(2026, 4, 16)),   # first day after B
    "fail_0520": (D(2026, 5, 20), D(2026, 5, 20)),   # fails in test period
    "fail_0615": (D(2026, 6, 15), D(2026, 6, 15)),   # after the val bound
    "healthy": (None, D(2026, 6, 30)),
    "gone_0401": (None, D(2026, 4, 1)),              # leaves the fleet before B
    "gone_0501": (None, D(2026, 5, 1)),
}


def _old_targets(df, cfg):
    """The pre-fix rule (features.py before 2026-10-26), kept here as reference."""
    dtf = (pl.col("fail_date") - pl.col("date")).dt.total_days()
    tcens = (pl.col("last_date") - pl.col("date")).dt.total_days()
    return df.with_columns(
        pl.col("fail_date").is_not_null().cast(pl.Int8).alias("event"),
        pl.when(pl.col("fail_date").is_not_null()).then(dtf).otherwise(tcens).alias("t"),
        (dtf.fill_null(10**6) <= cfg.horizon).cast(pl.Int8).alias("label30"))


def _frame(cfg):
    rows = []
    for i, (d, (fd, ld)) in enumerate(DRIVES.items()):
        day = D(2026, 1, 1)
        while day <= ld:
            rows.append(dict(drive_id=d, date=day, fail_date=fd, last_date=ld, h1000=(37 * i) % 1000))
            day += dt.timedelta(days=1)
    df = pl.DataFrame(rows, schema=dict(drive_id=pl.Utf8, date=pl.Date, fail_date=pl.Date, last_date=pl.Date, h1000=pl.Int64))
    df = _old_targets(df, cfg).with_columns(
        pl.when(pl.col("date") <= cfg.train_last).then(pl.lit("train"))
        .when(pl.col("date").is_between(cfg.val_start, cfg.val_end)).then(pl.lit("val"))
        .when(pl.col("date").is_between(cfg.test_start, cfg.test_end)).then(pl.lit("test")).alias("split"),
        pl.lit(1.0, dtype=pl.Float32).alias("w"))
    return df


def _old_train_sample(df, cfg):
    dtf = (pl.col("fail_date") - pl.col("date")).dt.total_days()
    near = dtf.fill_null(10**6) <= cfg.near_fail_days
    keep = ((pl.col("date").dt.ordinal_day() + pl.col("h1000")) % cfg.neg_every == 0)
    return df.filter(near | keep).with_columns(pl.when(near).then(1.0).otherwise(float(cfg.neg_every)).cast(pl.Float32).alias("w"))


def _split(cfg, s):
    return _frame(cfg).filter(pl.col("split") == s)


def test_config_bounds(cfg):
    assert cfg.surv_bound == {"train": B_TRAIN, "val": B_VAL, "test": None}
    assert cfg.train_last == D(2026, 3, 16)


def test_no_train_row_looks_past_boundary(cfg):
    tr = F.apply_bounds(_split(cfg, "train"), cfg, "train")
    assert tr.height > 0
    end = tr.select(pl.col("date") + pl.duration(days=pl.col("t")))["date"]
    assert end.max() <= B_TRAIN
    assert (end == B_TRAIN).any()             # censoring at B actually happens


def test_no_train_event_after_boundary(cfg):
    tr = F.apply_bounds(_split(cfg, "train"), cfg, "train")
    ev = tr.filter(pl.col("event") == 1)
    assert ev.height > 0 and ev["fail_date"].max() <= B_TRAIN
    # failures on or before B keep their exact time-to-failure
    assert (ev["t"] == (ev["fail_date"] - ev["date"]).dt.total_days()).all()
    assert set(ev["drive_id"].unique()) == {"fail_0301", "fail_0410", "fail_0415"}


def test_drive_failing_0520_is_censored_at_0415_in_train(cfg):
    tr = F.apply_bounds(_split(cfg, "train"), cfg, "train").filter(pl.col("drive_id") == "fail_0520")
    assert tr.height > 0
    assert (tr["event"] == 0).all()
    assert (tr["t"] == (pl.Series([B_TRAIN] * tr.height) - tr["date"]).dt.total_days()).all()
    # and the old rule really was leaking for this drive
    old = _split(cfg, "train").filter(pl.col("drive_id") == "fail_0520")
    assert (old["event"] == 1).all() and old["t"].max() > (B_TRAIN - D(2026, 1, 1)).days


def test_boundary_edges(cfg):
    tr = F.apply_bounds(_split(cfg, "train"), cfg, "train")
    g = lambda d: tr.filter(pl.col("drive_id") == d)
    assert (g("fail_0415")["event"] == 1).all()          # fail_date == B counts
    assert (g("fail_0416")["event"] == 0).all()          # one day later does not
    gone = g("gone_0401")                                 # left before B: censored at last_date
    assert (gone["event"] == 0).all() and (gone["t"] == (gone["last_date"] - gone["date"]).dt.total_days()).all()


def test_label30_unchanged(cfg):
    for s in ("train", "val", "test"):
        old = _split(cfg, s)
        new = F.survival_target(old, cfg, s)
        assert new["label30"].to_list() == old["label30"].to_list()
    # rows kept after re-sampling keep their label30 too
    tr = _split(cfg, "train")
    new = F.apply_bounds(tr, cfg, "train").join(tr.select("drive_id", "date", pl.col("label30").alias("old")), on=["drive_id", "date"])
    assert (new["label30"] == new["old"]).all()


def test_val_rows_bounded_at_0609(cfg):
    va = F.apply_bounds(_split(cfg, "val"), cfg, "val")
    end = va.select(pl.col("date") + pl.duration(days=pl.col("t")))["date"]
    assert end.max() <= B_VAL
    assert va.filter(pl.col("event") == 1)["fail_date"].max() <= B_VAL
    late = va.filter(pl.col("drive_id") == "fail_0615")
    assert (late["event"] == 0).all() and (late["t"] == (pl.Series([B_VAL] * late.height) - late["date"]).dt.total_days()).all()
    assert (va.filter(pl.col("drive_id") == "fail_0520")["event"] == 1).all()
    assert (va["w"] == 1.0).all() and va.height == _split(cfg, "val").height   # no re-sampling outside train


def test_test_rows_unchanged(cfg):
    old = _split(cfg, "test")
    new = F.apply_bounds(old, cfg, "test")
    assert new.select("t", "event", "w").equals(old.select("t", "event", "w"))


def test_train_sampling_uses_only_failures_up_to_boundary(cfg):
    tr = _split(cfg, "train")
    new = F.apply_bounds(tr, cfg, "train")
    # rows of drives failing after B are sampled like healthy rows
    late = new.filter(pl.col("drive_id").is_in(["fail_0416", "fail_0520"]))
    assert (late["w"] == cfg.neg_every).all()
    exp = tr.filter(pl.col("drive_id").is_in(["fail_0416", "fail_0520"])).filter(
        ((pl.col("date").dt.ordinal_day() + pl.col("h1000")) % cfg.neg_every) == 0)
    assert late.height == exp.height
    # near-failure rows before B still all kept with weight 1
    nb = new.filter((pl.col("drive_id") == "fail_0410") & ((pl.col("fail_date") - pl.col("date")).dt.total_days() <= 60))
    assert nb.height == tr.filter((pl.col("drive_id") == "fail_0410") & ((pl.col("fail_date") - pl.col("date")).dt.total_days() <= 60)).height
    assert (nb["w"] == 1.0).all()


def test_resampling_old_parquet_equals_bounded_sampling_and_is_idempotent(cfg):
    tr = _split(cfg, "train")
    direct = F.apply_bounds(tr, cfg, "train").sort("drive_id", "date")
    from_old = F.apply_bounds(_old_train_sample(tr, cfg), cfg, "train").sort("drive_id", "date")
    assert from_old.equals(direct)
    assert F.apply_bounds(from_old, cfg, "train").equals(from_old)


def test_load_reapplies_bounds_on_old_parquet(cfg, tmp_path):
    c = Cfg(root=str(tmp_path / "new"), local_root=str(tmp_path / "loc"), feat_root=str(tmp_path / "old"))
    for s in ("train", "val", "test"):
        part = _split(cfg, s)
        if s == "train": part = _old_train_sample(part, cfg)
        os.makedirs(c.feat(s), exist_ok=True); part.drop("split").write_parquet(c.feat(s, "b000.parquet"))
    tr = F.load(c, "train", columns=["drive_id", "date", "t", "event", "w", "label30"])
    assert tr.columns == ["drive_id", "date", "t", "event", "w", "label30"]
    end = tr.select(pl.col("date") + pl.duration(days=pl.col("t")))["date"]
    assert end.max() <= B_TRAIN
    assert tr.filter(pl.col("drive_id") == "fail_0520")["event"].sum() == 0
    va = F.load(c, "val")
    assert va.select(pl.col("date") + pl.duration(days=pl.col("t")))["date"].max() <= B_VAL
    te = F.load(c, "test").sort("drive_id", "date")
    assert te.select("t", "event").equals(_split(cfg, "test").sort("drive_id", "date").select("t", "event"))


def test_hazard_bins_keep_rows_censored_at_exactly_30():
    import numpy as np
    from hpe_v2 import models as M
    d = pl.DataFrame(dict(t=[3, 10, 30, 30, 29, 31, 45], event=[1, 1, 1, 0, 0, 0, 1]))
    y, known = M._bin(d)
    assert y.tolist() == [0, 1, 2, 3, 3, 3, 3]
    assert known.tolist() == [True, True, True, True, False, True, True]
