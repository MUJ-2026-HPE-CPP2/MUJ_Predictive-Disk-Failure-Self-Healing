"""Orchestrates every step. Each step checkpoints to cfg.work (Google Drive in
Colab) and is skipped on rerun once its .done marker exists."""
import gc
import glob
import json
import os
import shutil
import time

import numpy as np
import polars as pl

from . import anomaly, evaluate, features, ingest, models, sequence

MODEL_STEPS = ["lgbm", "hazard", "aft", "cox", "tcn", "teammate"]
BASE_COLS = ["drive_id", "date", "label30", "t", "event", "smart_rule"]


def _done(cfg, name):
    return os.path.exists(cfg.p(f"{name}.done"))


def _mark(cfg, name):
    open(cfg.p(f"{name}.done"), "w").close()


def migrate_legacy(cfg):
    """Copy checkpoints from an older local /content/hpe_v2_work run to Drive."""
    old = cfg.legacy_work
    if not os.path.isdir(old) or os.path.abspath(old) == os.path.abspath(cfg.work):
        return
    for name in ["daily", "feat", "drives.parquet", "anomaly_train.parquet", "anomaly_val.parquet",
                 "anomaly_test.parquet", "lgbm.txt", "hazard.txt"]:
        src, dst = os.path.join(old, name), cfg.p(name)
        if os.path.exists(src) and not os.path.exists(dst):
            print("copying", src, "->", dst, flush=True)
            (shutil.copytree if os.path.isdir(src) else shutil.copyfile)(src, dst)


def step_ingest(cfg, csv_dir=None):
    migrate_legacy(cfg)
    if csv_dir is None:
        ingest.ingest_backblaze(cfg)
    else:
        ingest.ingest_dir(cfg, csv_dir)
    return features.drive_table(cfg)


def step_features(cfg, drives):
    features.build(cfg, drives)
    an = anomaly.fit_score(cfg, features.load)
    if not _done(cfg, "base"):  # small label/score table every model's preds join onto
        for s in ("val", "test"):
            b = features.load(cfg, s, columns=BASE_COLS)
            b.join(pl.read_parquet(an.format(split=s)), on=["drive_id", "date"], how="left") \
             .write_parquet(cfg.p(f"base_{s}.parquet"))
        cats = sorted(features.load(cfg, "train", columns=["model"])["model"].unique().to_list())
        json.dump(cats, open(cfg.p("model_cats.json"), "w"))
        _mark(cfg, "base")
    return an


def _train_frame(cfg, an, cap=None):
    tr = features.load(cfg, "train", an)
    if cap and tr.height > cap:
        near = tr["w"] == 1.0
        n_near = int(near.sum())
        keep_frac = max(0.0, (cap - n_near) / max(1, tr.height - n_near))
        rng = np.random.default_rng(cfg.seed)
        m = near.to_numpy() | (rng.random(tr.height) < keep_frac)
        tr = tr.filter(pl.Series(m)).with_columns(
            pl.when(pl.col("w") == 1.0).then(pl.col("w")).otherwise(pl.col("w") / keep_frac).alias("w"))
        print(f"train rows capped to {tr.height:,} (healthy rows kept {keep_frac:.3f}, reweighted)", flush=True)
    return tr


def _X(cfg, df):
    return models.to_pandas(df, json.load(open(cfg.p("model_cats.json"))))


def _save_pred(cfg, name, split, df, cols):
    out = df.select("drive_id", "date").with_columns(
        [pl.Series(k, np.asarray(v, dtype=np.float32)) for k, v in cols.items()])
    path = cfg.p(f"pred_{name}_{split}.parquet")
    out.write_parquet(path + ".tmp"); os.replace(path + ".tmp", path)


TRAIN = {"lgbm": models.train_lgbm, "hazard": models.train_hazard,
         "aft": models.train_aft, "cox": models.train_cox}
FILE = {"lgbm": "lgbm.txt", "hazard": "hazard.txt", "aft": "aft.json", "cox": "cox.json"}


def _predict(name, m, X):
    if name == "lgbm":
        return {"lgbm": m.predict(X)}
    if name == "hazard":
        return {"hazard": models.hazard_p30(m, X)}
    if name == "aft":
        p, d = models.aft_p30(m, X)
        return {"aft": p, "aft_pred_days": d}
    return {"cox": models.cox_risk(m, X)}


def _load_model(name, path):
    if name in ("lgbm", "hazard"):
        import lightgbm as lgb
        return lgb.Booster(model_file=path)
    import xgboost as xgb
    b = xgb.Booster(); b.load_model(path)
    return b


def step_model(cfg, an, name):
    """Train one boosting model (or reload it if its file exists), save it,
    then score val and test one split at a time and save predictions."""
    if _done(cfg, f"pred_{name}"):
        print(name, "already done", flush=True); return
    t0 = time.time()
    mpath = cfg.p(FILE[name])
    if os.path.exists(mpath):
        print("loading saved", mpath, flush=True)
        m = _load_model(name, mpath)
    else:
        cap = cfg.train_row_cap_xgb if name in ("aft", "cox") else None
        tr = _train_frame(cfg, an, cap); Xtr = _X(cfg, tr)
        tr = tr.select("label30", "t", "event", "w")
        va = features.load(cfg, "val", an); Xva = _X(cfg, va)
        va = va.select("label30", "t", "event", "w")
        gc.collect()
        kw = {"ckpt": cfg.p(f"{name}_ckpt.json")} if name in ("aft", "cox") else {}
        m = TRAIN[name](cfg, Xtr, tr, Xva, va, **kw)
        tmp = mpath.replace(".", ".tmp.", 1) if mpath.endswith(".json") else mpath + ".tmp"
        m.save_model(tmp); os.replace(tmp, mpath)
        del Xtr, tr, Xva, va; gc.collect()
        print(f"{name} trained in {time.time() - t0:.0f}s", flush=True)
    for s in ("val", "test"):
        df = features.load(cfg, s, an); X = _X(cfg, df)
        _save_pred(cfg, name, s, df, _predict(name, m, X))
        del df, X; gc.collect()
    _mark(cfg, f"pred_{name}")
    print(f"{name} predictions saved ({time.time() - t0:.0f}s)", flush=True)


def step_tcn(cfg, drives):
    if _done(cfg, "pred_tcn"):
        print("tcn already done", flush=True); return
    D, ids = sequence.build_tensor(cfg, drives)
    cols = ["drive_id", "date", "label30", "w"]
    d = {s: features.load(cfg, s, columns=cols) for s in ("train", "val", "test")}
    out = sequence.train_and_score(cfg, D, ids, drives, d["train"], d["val"], d["test"])
    for s in ("val", "test"):
        _save_pred(cfg, "tcn", s, out[s], {"tcn": out[s]["tcn"].to_numpy()})
    del D, d, out; gc.collect()
    _mark(cfg, "pred_tcn")


def load_scores(cfg, split):
    df = pl.read_parquet(cfg.p(f"base_{split}.parquet"))
    for name in MODEL_STEPS:
        p = cfg.p(f"pred_{name}_{split}.parquet")
        if os.path.exists(p) and _done(cfg, f"pred_{name}"):
            df = df.join(pl.read_parquet(p), on=["drive_id", "date"], how="left")
        else:
            print(f"[{split}] no predictions for {name} yet - skipped in evaluation", flush=True)
    return df


LABELS = {"teammate": "teammate approach (re-implemented)", "smart_rule": "SMART 5/197/198 > 0 rule",
          "anomaly_if": "isolation-forest anomaly", "lgbm": "plain LightGBM (v2 features)",
          "hazard": "discrete-time hazard", "aft": "XGBoost AFT survival", "cox": "XGBoost Cox",
          "tcn": "TCN sequence model", "ens_aft_tcn": "ensemble AFT+TCN (v2 main)"}
MODELS = ["smart_rule", "anomaly_if", "teammate", "lgbm", "hazard", "aft", "cox", "tcn", "ens_aft_tcn"]


def step_evaluate(cfg, baseline):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from sklearn.metrics import precision_recall_curve
    val, test = load_scores(cfg, "val"), load_scores(cfg, "test")
    if "aft" in test.columns and "tcn" in test.columns:
        # ranks against the VALIDATION distribution only (clean run: no test-fitted transform)
        val, test = evaluate.rank_ens(val, val, "aft", "tcn", "ens_aft_tcn"), evaluate.rank_ens(test, val, "aft", "tcn", "ens_aft_tcn")
    results = {"baseline_reference_from_repo": baseline, "models": {}}
    rows, curves = [], {}
    for m in MODELS:
        if m not in test.columns:
            continue
        r, (yt, st) = evaluate.evaluate_model(val, test, m, cfg.n_boot)
        results["models"][m] = r
        curves[m] = (yt, st)
        a = r["at_val_recall_8.7pct"]
        rows.append(dict(model=m, label=LABELS.get(m, m), test_precision=a["precision"], prec_lo=a["precision_ci"][0],
                         prec_hi=a["precision_ci"][1], test_recall=a["recall"], tp=a["tp"], fp=a["fp"],
                         n_failing=a["n_failing"], lift=a["lift"], drive_AP=r["test_drive_ap"],
                         prec_at_5_per_10k=r["budgets"]["5"]["precision"],
                         recall_at_5_per_10k=r["budgets"]["5"]["recall"],
                         policy_saving_pct=r["policy"]["saving_pct"]))
    t, e = test["t"].to_numpy(), test["event"].to_numpy()
    results["survival_metrics_test"] = {}
    for m in ("aft", "cox", "hazard", "tcn", "lgbm"):
        if m in test.columns:
            r = np.nan_to_num(test[m].to_numpy().astype(float))
            results["survival_metrics_test"][m] = dict(c_index_sample=evaluate.c_index(t, e, r),
                                                       td_auc=evaluate.td_auc(t, e, r))
    table = pl.DataFrame(rows)
    table.write_csv(os.path.join(cfg.out, "results_table.csv"))
    with open(os.path.join(cfg.out, "results.json"), "w") as fh:
        json.dump(results, fh, indent=2, default=float)
    fig, ax = plt.subplots(figsize=(7, 5))
    for m, (y, s) in curves.items():
        if y.sum():
            p, r, _ = precision_recall_curve(y, s)
            ax.plot(r, p, label=m)
    ax.scatter([baseline["recall"]], [baseline["precision"]], c="k", marker="*", s=150, label="teammate published (29e33824, quoted)")
    ax.set_xlabel("recall (drives)"); ax.set_ylabel("precision (drives)"); ax.set_xlim(0, 0.6)
    ax.set_title("Test window, per drive, 30-day horizon"); ax.legend(fontsize=8)
    fig.savefig(os.path.join(cfg.out, "pr_curves.png"), dpi=130, bbox_inches="tight")
    fig, ax = plt.subplots(figsize=(7, 4))
    for m, r in results["models"].items():
        ax.plot(evaluate.BUDGETS, [r["budgets"][str(b)]["recall"] for b in evaluate.BUDGETS], marker="o", label=m)
    ax.set_xscale("log"); ax.set_xlabel("false-alarm budget per 10k healthy drives (set on validation)")
    ax.set_ylabel("test recall"); ax.legend(fontsize=8)
    fig.savefig(os.path.join(cfg.out, "recall_at_budget.png"), dpi=130, bbox_inches="tight")
    fig, ax = plt.subplots(figsize=(7, 4))
    names = list(results["models"])
    ax.bar(names, [results["models"][n]["policy"]["saving_pct"] or 0 for n in names])
    ax.set_ylabel("% of failure cost avoided (placeholder costs)"); plt.xticks(rotation=30)
    fig.savefig(os.path.join(cfg.out, "policy_saving.png"), dpi=130, bbox_inches="tight")
    plt.close("all")
    return table, results


def step_teammate(cfg, an):
    """Teammate's two-stage LightGBM, re-implemented (src/hpe_v2/teammate.py)."""
    from . import teammate
    if _done(cfg, "pred_teammate"):
        print("teammate already done", flush=True); return
    t0 = time.time()
    tr = _train_frame(cfg, an, getattr(cfg, "teammate_row_cap", None) or (30000 if cfg.smoke else 3_000_000))
    Xtr = _X(cfg, tr)
    ytr, wtr, dtr = tr["label30"].to_numpy(), tr["w"].to_numpy(), tr["drive_id"].to_numpy()
    del tr; gc.collect()
    va = features.load(cfg, "val", an); Xva = _X(cfg, va)
    yva, dva = va["label30"].to_numpy(), va["drive_id"].to_numpy()
    del va; gc.collect()
    m, rep = teammate.train(cfg, Xtr, ytr, wtr, dtr, Xva, yva, dva)
    rep["train_rows"], rep["n_features"] = int(len(ytr)), int(Xtr.shape[1])
    del Xtr, Xva; gc.collect()
    for s in ("val", "test"):
        df = features.load(cfg, s, an); X = _X(cfg, df)
        _save_pred(cfg, "teammate", s, df, {"teammate": m.predict(X)})
        del df, X; gc.collect()
    rep["seconds"] = round(time.time() - t0)
    teammate.save_report(cfg, rep); _mark(cfg, "pred_teammate")
    print("teammate re-implementation done:", rep, flush=True)
