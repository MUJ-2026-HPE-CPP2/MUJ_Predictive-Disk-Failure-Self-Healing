"""Step 3 + baselines: XGBoost AFT and Cox survival models (GPU), a
discrete-time hazard model and a plain LightGBM classifier."""
import json
import os

import lightgbm as lgb
import numpy as np
import pandas as pd
import xgboost as xgb
from scipy.stats import norm

from .features import model_cols

BINS = [7, 14, 30]  # discrete-time bins: 0-7, 8-14, 15-30, >30 days


def to_pandas(df, cats):
    cols = model_cols(df)
    X = df.select(cols).to_pandas()
    X["model_cat"] = pd.Categorical(df["model"].to_list(), categories=cats)
    return X


def _best(bst):
    try:
        return bst.best_iteration + 1
    except AttributeError:
        return bst.num_boosted_rounds()


def gpu_ok():
    try:
        import torch
        return torch.cuda.is_available()
    except Exception:
        return False


def _xgb_params(obj):
    p = dict(tree_method="hist", device="cuda" if gpu_ok() else "cpu", eta=0.05, max_depth=6,
             min_child_weight=5, subsample=0.8, colsample_bytree=0.6, max_cat_to_onehot=1, max_bin=128)
    p.update(obj)
    return p


class _Log(xgb.callback.TrainingCallback):
    """Prints every 50 rounds with flush, and checkpoints the booster every 100
    rounds so a Colab drop resumes from the last checkpoint."""
    def __init__(self, ckpt):
        self.ckpt = ckpt

    def after_iteration(self, model, epoch, evals_log):
        if epoch % 50 == 0:
            last = {k: {m: round(v[-1], 5) for m, v in d.items()} for k, d in evals_log.items()}
            print(f"[{epoch}] {last}", flush=True)
        if self.ckpt and epoch % 100 == 99:
            tmp = self.ckpt[:-5] + ".tmp.json"
            model.save_model(tmp); os.replace(tmp, self.ckpt)
        return False


def _xgb_train(cfg, params, dtr, dva, ckpt):
    import os as _os
    start = ckpt if ckpt and _os.path.exists(ckpt) else None
    rounds = cfg.boost_rounds
    if start:
        b = xgb.Booster(); b.load_model(start)
        rounds = max(1, rounds - b.num_boosted_rounds())
        print(f"resuming from checkpoint {start} ({b.num_boosted_rounds()} rounds done)", flush=True)
    return xgb.train(params, dtr, rounds, evals=[(dva, "val")], early_stopping_rounds=30,
                     verbose_eval=False, callbacks=[_Log(ckpt)], xgb_model=start)


def _aft_dm(X, d):
    m = xgb.DMatrix(X, enable_categorical=True, weight=d["w"].to_numpy())
    t = d["t"].to_numpy().astype(float) + 1.0
    m.set_float_info("label_lower_bound", t)
    m.set_float_info("label_upper_bound", np.where(d["event"].to_numpy() == 1, t, np.inf))
    return m


def train_aft(cfg, Xtr, tr, Xva, va, ckpt=None):
    params = _xgb_params(dict(objective="survival:aft", eval_metric="aft-nloglik",
                              aft_loss_distribution="normal", aft_loss_distribution_scale=1.0))
    return _xgb_train(cfg, params, _aft_dm(Xtr, tr), _aft_dm(Xva, va), ckpt)


def aft_p30(bst, X, horizon=30):
    pred = bst.predict(xgb.DMatrix(X, enable_categorical=True), iteration_range=(0, _best(bst)))
    return norm.cdf((np.log(horizon + 1.0) - np.log(np.maximum(pred, 1e-6))) / 1.0), pred


def _cox_dm(X, d):
    t = d["t"].to_numpy().astype(float) + 1.0
    y = np.where(d["event"].to_numpy() == 1, t, -t)
    return xgb.DMatrix(X, label=y, weight=d["w"].to_numpy(), enable_categorical=True)


def train_cox(cfg, Xtr, tr, Xva, va, ckpt=None):
    params = _xgb_params(dict(objective="survival:cox", eval_metric="cox-nloglik"))
    return _xgb_train(cfg, params, _cox_dm(Xtr, tr), _cox_dm(Xva, va), ckpt)


def cox_risk(bst, X):
    return bst.predict(xgb.DMatrix(X, enable_categorical=True), iteration_range=(0, _best(bst)))


def _lgb_params(**kw):
    p = dict(learning_rate=0.05, num_leaves=63, min_data_in_leaf=100, feature_fraction=0.6,
             bagging_fraction=0.8, bagging_freq=1, verbose=-1, num_threads=os.cpu_count())
    p.update(kw)
    return p


def _bin(d):
    t, e = d["t"].to_numpy(), d["event"].to_numpy()
    y = np.digitize(t, BINS, right=True)          # 0..3
    # known: failed, or observed (event-free) for at least 30 days. t == 30 with
    # event 0 means no failure on days 0..30, i.e. label30 = 0 (class 3). Before the
    # leak fix this was `t > 30`; with targets censored at 2026-04-15 every train row
    # dated 2026-03-16 has t == 30, and `>` would have silently dropped that day.
    known = (e == 1) | (t >= BINS[-1])
    return np.where(e == 1, y, 3), known


def train_hazard(cfg, Xtr, tr, Xva, va):
    ytr, ktr = _bin(tr)
    yva, kva = _bin(va)
    dtr = lgb.Dataset(Xtr[ktr], ytr[ktr], weight=tr["w"].to_numpy()[ktr])
    dva = lgb.Dataset(Xva[kva], yva[kva], reference=dtr)
    return lgb.train(_lgb_params(objective="multiclass", num_class=4), dtr, cfg.boost_rounds,
                     valid_sets=[dva], callbacks=[lgb.early_stopping(50), lgb.log_evaluation(50)])


def hazard_p30(m, X):
    return m.predict(X)[:, :3].sum(1)


def train_lgbm(cfg, Xtr, tr, Xva, va):
    dtr = lgb.Dataset(Xtr, tr["label30"].to_numpy(), weight=tr["w"].to_numpy())
    dva = lgb.Dataset(Xva, va["label30"].to_numpy(), reference=dtr)
    return lgb.train(_lgb_params(objective="binary", metric="average_precision"), dtr, cfg.boost_rounds,
                     valid_sets=[dva], callbacks=[lgb.early_stopping(50), lgb.log_evaluation(50)])


def save_scores(path, df, scores):
    import polars as pl
    out = df.select("drive_id", "date", "label30", "t", "event", "smart_rule")
    out = out.with_columns([pl.Series(k, np.asarray(v, dtype=np.float32)) for k, v in scores.items()])
    if os.path.exists(path):
        old = pl.read_parquet(path)
        keep = [c for c in old.columns if c not in out.columns]
        out = out.join(old.select(["drive_id", "date"] + keep), on=["drive_id", "date"], how="left")
    out.write_parquet(path)
