"""Clean-run tests (2026-10-26).
  1. no train row uses information after 2026-04-15 (cfg.surv_bound['train'])
  2. anomaly forests and the TCN are fitted only on the capped train sample
  3. no fitted parameter (ranks, thresholds, budgets) depends on test data
Synthetic data in a temp folder; the last tests also read the smoke run's
clean_checks.json when it exists."""
import datetime as dt
import json
import os
import sys

HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, "..", "src")); sys.path.insert(0, HERE)
import numpy as np
import polars as pl
import pytest

from hpe_v2.config import Cfg
from hpe_v2 import anomaly as A
from hpe_v2 import evaluate as E
from hpe_v2 import features as F
from hpe_v2 import improve as I
from test_targets import _frame

BOUND = dt.date(2026, 4, 15)


@pytest.fixture(scope="module")
def cfg(tmp_path_factory):
    c = Cfg(root=str(tmp_path_factory.mktemp("root")), local_root=str(tmp_path_factory.mktemp("local")))
    c.n_buckets = 1
    df = _frame(c)
    rng = np.random.default_rng(0)
    df = df.with_columns(pl.lit("M1").alias("model"), pl.lit("M1").alias("family"),
                         *[pl.Series(col, rng.gamma(1.0, 2.0, df.height).astype(np.float32)) for col in A.IF_COLS])
    for s in ("train", "val", "test"):
        os.makedirs(c.feat(s), exist_ok=True)
        df.filter(pl.col("split") == s).write_parquet(c.feat(s, "b0.parquet"))
    return c


# ---------- 1. no train information after the bound ----------
def test_train_rows_use_nothing_after_bound(cfg):
    tr = F.load(cfg, "train")
    assert tr["date"].max() <= cfg.train_last
    assert tr.select((pl.col("date") + pl.duration(days=pl.col("t"))).max()).item() <= BOUND
    assert tr.filter((pl.col("event") == 1) & (pl.col("fail_date") > BOUND)).height == 0
    # label30 needs failures up to date+30 <= 2026-04-15: never a failure after the bound
    assert tr.filter((pl.col("label30") == 1) & (pl.col("fail_date") > BOUND)).height == 0
    # drives failing after the bound are in train only as censored rows
    late = tr.filter(pl.col("drive_id").is_in(["fail_0416", "fail_0520", "fail_0615"]))
    assert late.height > 0 and late["event"].sum() == 0


def test_train_sample_identical_whatever_happens_after_bound(cfg):
    """Moving every post-bound failure must not change one train row."""
    raw = pl.read_parquet(cfg.feat("train", "*.parquet"))
    moved = raw.with_columns(pl.when(pl.col("fail_date") > BOUND).then(pl.lit(dt.date(2026, 6, 29)))
                             .otherwise(pl.col("fail_date")).alias("fail_date"))
    a = F.apply_bounds(raw, cfg, "train").drop("fail_date").sort("drive_id", "date")
    b = F.apply_bounds(moved, cfg, "train").drop("fail_date").sort("drive_id", "date")
    assert a.equals(b)


def test_families_use_only_train_period_drives(cfg):
    d = pl.DataFrame(dict(drive_id=[f"d{i}" for i in range(120)],
                          model=["OLD"] * 60 + ["NEWMODEL"] * 60,
                          first_date=[dt.date(2026, 1, 1)] * 60 + [dt.date(2026, 5, 1)] * 60))
    old_smoke = cfg.smoke; cfg.smoke = True     # threshold 50 drives
    try:
        fam = F.train_families(cfg, d)
    finally:
        cfg.smoke = old_smoke
    f = dict(zip(fam["drive_id"], fam["family"]))
    assert f["d0"] == "OLD" and f["d119"] == "other_NE"   # 60 NEWMODEL drives, all first seen after train


# ---------- 2. anomaly + TCN fitted only on the capped sample ----------
def test_anomaly_fits_only_capped_healthy_train_rows(cfg, monkeypatch):
    loaded, fits = [], []
    real_fit = A.IsolationForest.fit
    def rec_fit(self, X, *a, **k):
        fits.append((len(X), list(loaded))); return real_fit(self, X, *a, **k)
    monkeypatch.setattr(A.IsolationForest, "fit", rec_fit)
    def load(c, s):
        loaded.append(s); return F.load(c, s)
    fam = pl.DataFrame(dict(drive_id=F.load(cfg, "train")["drive_id"].unique())).with_columns(pl.lit("FAM").alias("family"))
    A.fit_score(cfg, load, families=fam)
    tr = F.load(cfg, "train")
    assert sum(n for n, _ in fits) == min(50000, int((tr["label30"] == 0).sum()))
    assert all(seen == ["train"] for _, seen in fits)            # fitted before val/test were read
    at = pl.read_parquet(cfg.p("anomaly_train.parquet"))
    assert at.select("drive_id", "date").sort("drive_id", "date").equals(tr.select("drive_id", "date").sort("drive_id", "date"))
    for s in ("val", "test"):
        os.remove(cfg.p(f"anomaly_{s}.parquet"))
    os.remove(cfg.p("anomaly_train.parquet"))


def test_tcn_trains_only_on_capped_train_anchors_past_windows(cfg, monkeypatch):
    torch = pytest.importorskip("torch")
    from hpe_v2 import sequence as Q
    cfg.seq_steps, cfg.tcn_epochs, cfg.seq_len = 3, 1, 5
    tr, va, te = (F.load(cfg, s, columns=["drive_id", "date", "label30", "w"]) for s in ("train", "val", "test"))
    drives = pl.DataFrame(dict(drive_id=pl.concat([tr, va, te])["drive_id"].unique().sort())).with_columns(pl.lit("FAM").alias("family"))
    n_days = (cfg.data_end - cfg.data_start).days + 1
    D = np.random.default_rng(0).random((drives.height, n_days, 12)).astype(np.float16)
    ids = drives.select("drive_id").with_row_index("di")
    calls, phase = [], {"p": "train"}
    real_call = Q.Gather.__call__
    def rec(self, di, dd):
        calls.append((phase["p"], np.asarray(di).copy(), np.asarray(dd).copy())); return real_call(self, di, dd)
    monkeypatch.setattr(Q.Gather, "__call__", rec)
    real_pred = Q.predict
    def pred(*a, **k):
        old = phase["p"]; phase["p"] = "predict"
        try: return real_pred(*a, **k)
        finally: phase["p"] = old
    monkeypatch.setattr(Q, "predict", pred)
    out = Q.train_and_score(cfg, D, ids, drives, tr, va, te)
    train_calls = [c for c in calls if c[0] == "train"]
    assert train_calls
    a_tr = tr.join(ids, on="drive_id")
    allowed = set(zip(a_tr["di"].to_list(), a_tr.select((pl.col("date") - pl.lit(cfg.data_start)).dt.total_days())[:, 0].to_list()))
    last = (cfg.train_last - cfg.data_start).days
    for _, di, dd in train_calls:
        assert dd.max() <= last                                    # windows end on the anchor day <= 2026-03-16
        assert set(zip(di.tolist(), dd.tolist())) <= allowed       # every training anchor is a capped train row
    assert (Q.Gather(D, cfg.seq_len, "cpu").off <= 0).all()        # windows look back only
    assert out["test"].height == te.height and out["val"].height == va.height


# ---------- 3. no fitted parameter touches test ----------
def test_ensemble_rank_uses_validation_reference_only():
    rng = np.random.default_rng(1)
    val = pl.DataFrame(dict(a=rng.random(500), b=rng.random(500)))
    test = pl.DataFrame(dict(a=rng.random(300), b=rng.random(300)))
    t1 = E.rank_ens(test, val, "a", "b", "e")["e"].to_numpy()
    test2 = test.with_columns(pl.when(pl.int_range(pl.len()) > 0).then(pl.col("a") * 100).otherwise(pl.col("a")).alias("a"))
    t2 = E.rank_ens(test2, val, "a", "b", "e")["e"].to_numpy()
    assert t1[0] == t2[0]                     # row 0 unchanged when every other test row changes


def test_thresholds_independent_of_test_labels_and_scores():
    rng = np.random.default_rng(2)
    yv = (rng.random(4000) < 0.02).astype(int); sv = rng.random(4000) + yv
    yt = (rng.random(3000) < 0.02).astype(int); st = rng.random(3000) + yt
    r1 = I.tradeoff_rows("m", yv, sv, yt, st, 0)
    yt2 = (rng.random(3000) < 0.08).astype(int); st2 = rng.random(3000)   # different labels, different failure count
    r2 = I.tradeoff_rows("m", yv, sv, yt2, st2, 0)
    assert [r["threshold"] for r in r1] == [r["threshold"] for r in r2]
    assert [r["val_fp_allowed"] for r in r1] == [r["val_fp_allowed"] for r in r2]
    v = pl.DataFrame(dict(drive_id=np.arange(4000), label30=yv, m=sv))
    def thresholds(t):
        res, _ = E.evaluate_model(v, t, "m", 0)
        return [res["at_val_recall_8.7pct"]["threshold"]] + [b["threshold"] for b in res["budgets"].values()]
    t1 = pl.DataFrame(dict(drive_id=np.arange(3000), label30=yt, m=st))
    t2 = pl.DataFrame(dict(drive_id=np.arange(3000), label30=yt2, m=st2))
    assert thresholds(t1) == thresholds(t2)


def test_no_within_split_rank_left():
    """The old ensemble ranked each split within itself (df[c].rank()/df.height)."""
    src = os.path.join(HERE, "..", "src", "hpe_v2")
    for f in os.listdir(src):
        if f.endswith(".py"):
            code = "\n".join(l for l in open(os.path.join(src, f)) if not l.lstrip().startswith("#"))
            assert ".rank() / df.height" not in code and ".rank()/df.height" not in code, f


def test_clean_runner_copies_no_model_output():
    import ast
    tree = ast.parse(open(os.path.join(HERE, "..", "src", "run_clean.py")).read())
    copy = [n for n in tree.body if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "COPY"][0]
    assert ast.literal_eval(copy.value) == ["drives.parquet"]


SMOKE_CHECKS = os.environ.get("HPE_CLEAN_CHECKS", "/workspace/leaksmoke/drive/HPE_v2/hpe_v2_clean/clean_checks.json")


@pytest.mark.skipif(not os.path.exists(SMOKE_CHECKS), reason="no smoke run")
def test_smoke_run_inputs_came_from_capped_sample():
    c = json.load(open(SMOKE_CHECKS))
    assert c["train"]["max_date"] <= "2026-03-16" and c["train"]["max_date_plus_t"] <= "2026-04-15"
    assert c["anomaly"]["rows_match_capped_sample"] and c["anomaly"]["train_rows_scored"] == c["train"]["rows_capped"]
    assert c["tcn"]["train_anchor_rows"] == c["train"]["rows_capped"] and c["tcn"]["train_max_date"] <= "2026-03-16"
