"""Re-implementation of the teammate's two-stage LightGBM (repo
src/models/two_stage.py + configs/model.yaml, run 29e33824), trained on OUR
feature table and splits so it can be scored on exactly the same test drives.

The frozen run itself cannot be loaded: the repo's mlflow.db ends 2026-10-06
and does not contain run 29e33824 (repo docs/model_status_and_runbook.md, s.8).
Faithful to the repo:
  * LightGBM binary, num_leaves 31, lr 0.05, <=1000 trees, min_child_samples 200,
    reg_lambda 10, max_delta_step 1, feature_fraction 0.7, bagging 0.8/1
  * positive weight = (n_neg/n_pos) ** 0.5 ; early stopping 50 rounds on average
    precision over all positive + <=1.5M negative validation rows
  * Stage 1 candidates = rows >= the validation DRIVE-level threshold with the best
    precision at >= 50% drive recall
  * Stage 2 trained on candidate train rows with an out-of-fold (3 drive-hash folds,
    same tree count) Stage 1 score as an extra feature; min_child_samples 50
  * final = s1 for non-candidates; thr + (1-thr)*s2 for candidates
Differs (honestly): her 246 gold-table features vs our ~100 features; her 5M-row
train cap vs our row cap below; our healthy-row 1-in-7 subsampling weights.
"""
import json
import os

import lightgbm as lgb
import numpy as np
import polars as pl
from sklearn.metrics import precision_recall_curve

PARAMS = dict(objective="binary", num_leaves=31, learning_rate=0.05, min_child_samples=200,
              reg_lambda=10.0, max_delta_step=1.0, feature_fraction=0.7, bagging_fraction=0.8,
              bagging_freq=1, metric="average_precision", verbose=-1, seed=0)
N_TREES, ES, CAND_RECALL, N_FOLDS, POS_POWER, MAX_NEG_ES = 1000, 50, 0.5, 3, 0.5, 1_500_000


def weights(y, w):
    neg, pos = float(w[y == 0].sum()), float(w[y == 1].sum())
    return np.where(y == 1, w * (neg / max(pos, 1.0)) ** POS_POWER, w)


def es_subset(y, seed=0):
    neg = np.flatnonzero(y == 0)
    if len(neg) > MAX_NEG_ES:
        neg = np.random.default_rng(seed).choice(neg, MAX_NEG_ES, replace=False)
    return np.sort(np.concatenate([np.flatnonzero(y == 1), neg]))


def fit(X, y, w, Xe=None, ye=None, n_trees=N_TREES, extra=None, threads=None):
    p = {**PARAMS, **(extra or {}), "num_threads": threads or os.cpu_count()}
    d = lgb.Dataset(X, y, weight=weights(y, w))
    if Xe is None:
        return lgb.train(p, d, n_trees)
    de = lgb.Dataset(Xe, ye, reference=d)
    return lgb.train(p, d, n_trees, valid_sets=[de],
                     callbacks=[lgb.early_stopping(ES, verbose=False), lgb.log_evaluation(50)])


def trees(b):
    return int(b.best_iteration or b.num_trees())


def pred(b, X):
    return b.predict(X, num_iteration=trees(b))


def drive_threshold(drives, y, s, recall=CAND_RECALL):
    t = (pl.DataFrame({"d": drives, "y": y, "s": s}).group_by("d")
         .agg(pl.col("y").max(), pl.col("s").max()))
    yy, ss = t["y"].to_numpy(), t["s"].to_numpy()
    if yy.sum() == 0:
        return None
    pr, rc, th = precision_recall_curve(yy, ss)
    pr, rc = pr[:-1], rc[:-1]
    ok = np.flatnonzero(rc >= recall)
    return None if not len(ok) else float(th[ok[np.argmax(pr[ok])]])


def folds(drives, seed=0):
    return (pl.Series("d", drives).hash(seed=seed) % N_FOLDS).to_numpy().astype(np.int64)


def with_s1(X, s1, rows):
    Z = X.iloc[rows].copy()
    Z["stage1_score"] = s1[rows]
    return Z


class TwoStage:
    def __init__(self, s1, s2, thr):
        self.s1, self.s2, self.thr = s1, s2, thr

    def predict(self, X):
        a = pred(self.s1, X)
        if self.s2 is None:
            return a
        rows = np.flatnonzero(a >= self.thr)
        out = a.copy()
        if len(rows):
            out[rows] = self.thr + (1 - self.thr) * pred(self.s2, with_s1(X, a, rows))
        return out


def train(cfg, Xtr, ytr, wtr, dtr, Xva, yva, dva):
    """Returns (TwoStage, report). Resumable: each stage is saved as it finishes."""
    rep, P = {}, cfg.p
    es = es_subset(yva)
    if os.path.exists(P("teammate_s1.txt")):
        s1 = lgb.Booster(model_file=P("teammate_s1.txt"))
    else:
        print("teammate stage 1 ...", flush=True)
        s1 = fit(Xtr, ytr, wtr, Xva.iloc[es], yva[es])
        s1.save_model(P("teammate_s1.tmp.txt")); os.replace(P("teammate_s1.tmp.txt"), P("teammate_s1.txt"))
    rep["stage1_trees"] = trees(s1)
    v1 = pred(s1, Xva)
    thr = drive_threshold(dva, yva, v1)
    rep["candidate_recall"], rep["candidate_threshold"] = CAND_RECALL, thr
    if thr is None:
        rep["status"] = "candidate recall not reachable on validation"
        return TwoStage(s1, None, 1.0), rep
    oof_path = P("teammate_oof.npy")
    if os.path.exists(oof_path):
        oof = np.load(oof_path)
    else:
        oof, f = np.zeros(len(ytr)), folds(dtr)
        for k in range(N_FOLDS):
            print(f"teammate out-of-fold stage-1 model {k + 1}/{N_FOLDS} ...", flush=True)
            h = f == k
            if h.any():
                oof[h] = pred(fit(Xtr[~h], ytr[~h], wtr[~h], n_trees=rep["stage1_trees"]), Xtr[h])
        np.save(oof_path + ".tmp.npy", oof); os.replace(oof_path + ".tmp.npy", oof_path)
    tr_rows, va_rows = np.flatnonzero(oof >= thr), np.flatnonzero(v1 >= thr)
    rep["candidates"] = dict(train_rows=int(len(tr_rows)), train_positive_rows=int(ytr[tr_rows].sum()),
                             validation_rows=int(len(va_rows)), validation_positive_rows=int(yva[va_rows].sum()))
    if ytr[tr_rows].sum() < 20 or yva[va_rows].sum() < 5:
        rep["status"] = "too few candidate failures to train a second stage"
        return TwoStage(s1, None, thr), rep
    if os.path.exists(P("teammate_s2.txt")):
        s2 = lgb.Booster(model_file=P("teammate_s2.txt"))
    else:
        print("teammate stage 2 ...", flush=True)
        s2 = fit(with_s1(Xtr, oof, tr_rows), ytr[tr_rows], wtr[tr_rows],
                 with_s1(Xva, v1, va_rows), yva[va_rows], extra={"min_child_samples": 50})
        s2.save_model(P("teammate_s2.tmp.txt")); os.replace(P("teammate_s2.tmp.txt"), P("teammate_s2.txt"))
    rep["stage2_trees"], rep["status"] = trees(s2), "ok"
    return TwoStage(s1, s2, thr), rep


def save_report(cfg, rep):
    json.dump(rep, open(cfg.p("teammate.json"), "w"), indent=2)
