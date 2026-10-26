"""Round 2: cohort (same drive model, same day) features, full-data AFT and
per-family thresholds. Reads cfg.work (features + saved predictions), writes
<ROOT>/hpe_v2_round2. Each step: outputs first, then a .done marker; model
training checkpoints every 100 rounds (models._Log) and resumes."""
import gc
import glob
import json
import os
import time

import numpy as np
import pandas as pd
import polars as pl

from . import evaluate as E
from . import improve as I
from .features import model_cols, apply_bounds, BOUND_COLS

COHORT_SRC = [f"smart_{i}_raw" for i in (5, 187, 188, 197, 198)] + [f"s{i}_d30" for i in (5, 187, 188, 197, 198)]
PRIOR_N = 500.0   # smoothing (pseudo-drives) for the model-level failure rate


class Store(I.Store):
    def __init__(self, root):
        self.dir = os.path.join(root, "hpe_v2_round2"); os.makedirs(self.dir, exist_ok=True)


def _feat_glob(cfg, split): return cfg.feat(split, "*.parquet")


# ---------- A1: cohort features ----------
def model_fail_rate(cfg):
    """Per drive model, from TRAIN rows only: share of drives with a label30=1 row
    (i.e. failure within 30 days of a training row, never later than 2026-04-15),
    smoothed toward the global rate."""
    tr = apply_bounds(pl.scan_parquet(_feat_glob(cfg, "train")).select(["drive_id", "model", "label30"] + BOUND_COLS)
                      .collect(), cfg, "train") \
        .group_by("drive_id").agg(pl.col("model").first(), pl.col("label30").max())
    g = float(tr["label30"].mean())
    r = tr.group_by("model").agg(pl.len().alias("n"), pl.col("label30").sum().alias("f")).with_columns(
        ((pl.col("f") + PRIOR_N * g) / (pl.col("n") + PRIOR_N)).cast(pl.Float32).alias("c_model_fail_rate"))
    return r.select("model", "c_model_fail_rate"), g


def cohort_split(cfg, split, rates, g):
    """Weighted (w restores the train sampling) mean/std per (date, model) of
    log1p(clip(x,0)); features: z-score, x minus cohort mean, share of the cohort
    above zero, cohort size."""
    cols = list(dict.fromkeys(["drive_id", "date", "model", "w"] + COHORT_SRC + BOUND_COLS))
    df = apply_bounds(pl.scan_parquet(_feat_glob(cfg, split)).select(cols).collect(), cfg, split)  # bounded train sample + w
    lx = [pl.col(c).cast(pl.Float32).clip(lower_bound=0).log1p().alias(f"_l{c}") for c in COHORT_SRC]
    df = df.with_columns(lx)
    key = ["date", "model"]
    aggs = [pl.col("w").sum().alias("_W")]
    for c in COHORT_SRC:
        l = pl.col(f"_l{c}").fill_null(0)
        aggs += [(pl.col("w") * l).sum().alias(f"_s{c}"), (pl.col("w") * l * l).sum().alias(f"_q{c}"),
                 (pl.col("w") * (l > 0)).sum().alias(f"_p{c}")]
    st = df.group_by(key).agg(aggs)
    df = df.join(st, on=key, how="left")
    out = [pl.col("_W").cast(pl.Float32).alias("c_cohort_w")]
    for c in COHORT_SRC:
        m = pl.col(f"_s{c}") / pl.col("_W")
        sd = (pl.col(f"_q{c}") / pl.col("_W") - m * m).clip(lower_bound=0).sqrt()
        out += [((pl.col(f"_l{c}") - m) / (sd + 1e-3)).cast(pl.Float32).alias(f"c_{c}_z"),
                (pl.col(f"_l{c}") - m).cast(pl.Float32).alias(f"c_{c}_dmean"),
                (pl.col(f"_p{c}") / pl.col("_W")).cast(pl.Float32).alias(f"c_{c}_share_nz")]
    df = df.select(["drive_id", "date", "model"] + out).join(rates, on="model", how="left") \
        .with_columns(pl.col("c_model_fail_rate").fill_null(g).cast(pl.Float32)).drop("model")
    return df


def step_cohort(cfg, S):
    if S.done("cohort"):
        print("cohort already done"); return
    rates, g = model_fail_rate(cfg)
    S.write_csv("model_fail_rate_train.csv", rates.sort("c_model_fail_rate", descending=True))
    for s in ("train", "val", "test"):
        t0 = time.time(); p = S.p(f"cohort_{s}.parquet")
        if os.path.exists(p):
            print(s, "cohort exists"); continue
        df = cohort_split(cfg, s, rates, g)
        df.write_parquet(p + ".tmp", compression="zstd"); os.replace(p + ".tmp", p)
        print(f"cohort {s}: {df.height:,} rows, {df.width - 2} features ({time.time() - t0:.0f}s)", flush=True)
        del df; gc.collect()
    S.write_json("cohort_meta.json", dict(source_cols=COHORT_SRC, global_train_fail_rate=g, prior_n=PRIOR_N,
                                          note="cohort = same model, same date; train stats weighted by w"))
    S.mark("cohort")


def cohort_cols(S):
    return [c for c in pl.read_parquet_schema(S.p("cohort_test.parquet")) if c not in ("drive_id", "date")]


# ---------- data loading ----------
def load_split(cfg, S, split, cohort, files=None):
    df = apply_bounds(pl.read_parquet(files or _feat_glob(cfg, split)), cfg, split)   # leak-free t/event + train sample
    an = cfg.p(f"anomaly_{split}.parquet")       # pipeline used features.load(cfg, s, an)
    if os.path.exists(an):
        df = df.join(pl.read_parquet(an), on=["drive_id", "date"], how="left")
    if cohort:
        df = df.join(pl.read_parquet(S.p(f"cohort_{split}.parquet")), on=["drive_id", "date"], how="left")
    return df


def to_X(cfg, df, cohort_names):
    cats = json.load(open(cfg.p("model_cats.json")))
    base = [c for c in model_cols(df) if c not in cohort_names]
    X = df.select(base + [c for c in cohort_names if c in df.columns]).to_pandas()
    X["model_cat"] = pd.Categorical(df["model"].to_list(), categories=cats)
    return X


def cap_rows(cfg, tr, cap):
    """Exactly pipeline._train_frame's capping (same seed, same row order)."""
    if not cap or tr.height <= cap:
        return tr
    near = tr["w"] == 1.0
    n_near = int(near.sum())
    keep_frac = max(0.0, (cap - n_near) / max(1, tr.height - n_near))
    rng = np.random.default_rng(cfg.seed)
    m = near.to_numpy() | (rng.random(tr.height) < keep_frac)
    tr = tr.filter(pl.Series(m)).with_columns(
        pl.when(pl.col("w") == 1.0).then(pl.col("w")).otherwise(pl.col("w") / keep_frac).alias("w"))
    print(f"train rows capped to {tr.height:,} (healthy kept {keep_frac:.3f})", flush=True)
    return tr


# ---------- A2 / B: AFT variants ----------
VARIANTS = {  # name: (use cohort features, row cap)
    "aft_cohort_cap": (True, "cap"),
    "aft_full": (False, None),
    "aft_cohort_full": (True, None),
}


def _qdm(X, d, ref=None):
    import xgboost as xgb
    t = d["t"].to_numpy().astype(float) + 1.0
    up = np.where(d["event"].to_numpy() == 1, t, np.inf)
    return xgb.QuantileDMatrix(X, weight=d["w"].to_numpy(), label_lower_bound=t, label_upper_bound=up,
                               enable_categorical=True, max_bin=128, ref=ref)


def train_variant(cfg, S, name):
    from . import models as M
    import xgboost as xgb
    if S.done(f"train_{name}"):
        print(name, "already trained"); return
    cohort, cap = VARIANTS[name]
    cap = cfg.train_row_cap_xgb if cap == "cap" else None
    cn = cohort_cols(S) if cohort else []
    t0 = time.time()
    tr = cap_rows(cfg, load_split(cfg, S, "train", cohort), cap)
    print(f"{name}: {tr.height:,} train rows", flush=True)
    Xtr = to_X(cfg, tr, cn); ytr = tr.select("t", "event", "w"); del tr; gc.collect()
    dtr = _qdm(Xtr, ytr); del Xtr; gc.collect()
    va = load_split(cfg, S, "val", cohort)
    Xva = to_X(cfg, va, cn); yva = va.select("t", "event", "w"); del va; gc.collect()
    dva = _qdm(Xva, yva, ref=dtr); del Xva; gc.collect()
    params = M._xgb_params(dict(objective="survival:aft", eval_metric="aft-nloglik",
                                aft_loss_distribution="normal", aft_loss_distribution_scale=1.0))
    print("params", params, flush=True)
    m = M._xgb_train(cfg, params, dtr, dva, S.p(f"{name}_ckpt.json"))
    mp = S.p(f"{name}.json"); m.save_model(S.p(f"{name}.tmp.json")); os.replace(S.p(f"{name}.tmp.json"), mp)
    S.write_json(f"train_{name}.json", dict(rows=int(dtr.num_row()), features=int(dtr.num_col()), cohort=cohort, cap=cap,
                                            best_iteration=M._best(m), seconds=time.time() - t0, params=params))
    del dtr, dva; gc.collect(); S.mark(f"train_{name}")


def predict_variant(cfg, S, name):
    from . import models as M
    import xgboost as xgb
    if S.done(f"pred_{name}"):
        print(name, "predictions already done"); return
    cohort = VARIANTS[name][0]; cn = cohort_cols(S) if cohort else []
    b = xgb.Booster(); b.load_model(S.p(f"{name}.json"))
    for s in ("val", "test"):
        out = []
        for f in sorted(glob.glob(_feat_glob(cfg, s))):   # one bucket at a time keeps memory low
            df = load_split(cfg, S, s, cohort, files=f)
            if df.height == 0: continue
            p, d = M.aft_p30(b, to_X(cfg, df, cn))
            out.append(df.select("drive_id", "date").with_columns(pl.Series(name, p.astype(np.float32)),
                                                                pl.Series(f"{name}_pred_days", d.astype(np.float32))))
        pl.concat(out).write_parquet(S.p(f"pred_{name}_{s}.parquet"))
    S.mark(f"pred_{name}")


def val_ap(cfg, S, col, src="r2"):
    val = pl.read_parquet(cfg.p("base_val.parquet"), columns=["drive_id", "date", "label30"])
    p = S.p(f"pred_{col}_val.parquet") if src == "r2" else cfg.p(f"pred_{col}_val.parquet")
    d = I.drive_table(val.join(pl.read_parquet(p, columns=["drive_id", "date", col]), on=["drive_id", "date"], how="left"), [col])
    from sklearn.metrics import average_precision_score
    return float(average_precision_score(d["y"].to_numpy(), np.nan_to_num(d[col].to_numpy().astype(float), nan=-1)))


def cohort_helped(cfg, S):
    a, b = val_ap(cfg, S, "aft_cohort_cap"), val_ap(cfg, S, "aft", src="v1")
    S.write_json("ablation_val.json", dict(val_drive_ap_aft_cohort_cap=a, val_drive_ap_aft_v1=b, cohort_helped=a > b,
                                           note="decision uses VALIDATION only"))
    return a > b


# ---------- C: per-family thresholds ----------
def family_oof_prob(yv, sv, gv, st, gt, min_fail=15, folds=5, seed=42):
    """Per-family isotonic calibration (families with >= min_fail failing val
    drives get their own; the rest share a pooled one). Validation gets 5-fold
    out-of-fold probabilities (so thresholds are not picked on the fit data);
    test uses calibrators fit on all validation drives. One global threshold on
    these probabilities = a different raw threshold per family."""
    from sklearn.isotonic import IsotonicRegression
    from sklearn.model_selection import StratifiedKFold
    nf = pd.Series(yv).groupby(gv).sum()
    big = set(nf[nf >= min_fail].index)
    kv = np.where(np.isin(gv, list(big)), gv, "__pooled__"); kt = np.where(np.isin(gt, list(big)), gt, "__pooled__")
    iso = lambda: IsotonicRegression(out_of_bounds="clip", y_min=0, y_max=1)
    oof = np.zeros(len(yv)); pt = np.zeros(len(gt))
    for tr, te in StratifiedKFold(folds, shuffle=True, random_state=seed).split(sv.reshape(-1, 1), yv):
        for k in np.unique(kv):
            a, b = tr[kv[tr] == k], te[kv[te] == k]
            if len(b) == 0: continue
            oof[b] = iso().fit(sv[a], yv[a]).predict(sv[b]) if len(a) and yv[a].sum() else 0.0
    for k in np.unique(kt):
        a, b = kv == k, kt == k
        pt[b] = iso().fit(sv[a], yv[a]).predict(st[b]) if a.sum() and yv[a].sum() else 0.0
    # tiny tie-break by raw rank so equal isotonic plateaus still order drives
    rv = I._rank_to(sv, sv) * 1e-6; rt = I._rank_to(sv, st) * 1e-6
    return oof + rv, pt + rt, sorted(big)


# ---------- D: evaluation ----------
def score_frames(cfg, S, variants):
    val = pl.read_parquet(cfg.p("base_val.parquet")); test = pl.read_parquet(cfg.p("base_test.parquet"))
    for s, df in (("val", val), ("test", test)):
        for m in ("aft", "tcn"):
            p = cfg.p(f"pred_{m}_{s}.parquet")
            if os.path.exists(p): df = df.join(pl.read_parquet(p, columns=["drive_id", "date", m]), on=["drive_id", "date"], how="left")
        for v in variants:
            df = df.join(pl.read_parquet(S.p(f"pred_{v}_{s}.parquet"), columns=["drive_id", "date", v]), on=["drive_id", "date"], how="left")
        if os.path.exists(cfg.p("families.parquet")):   # clean run: train-period families
            fam = pl.read_parquet(cfg.p("families.parquet"))
        else:
            fam = pl.read_parquet(_feat_glob(cfg, s), columns=["drive_id", "family"]).unique("drive_id")
        df = df.join(fam, on="drive_id", how="left")
        if s == "val": val = df
        else: test = df
    return val, test


def ens(df, a, b, name, ref):
    """Rank average against the VALIDATION frame `ref` (same as pipeline.step_evaluate)."""
    return E.rank_ens(df, ref, a, b, name)


def step_evaluate(cfg, S, n_boot=2000):
    if S.done("evaluate"):
        print("evaluate already done"); return pl.read_csv(S.p("round2_results.csv"))
    variants = [v for v in VARIANTS if S.done(f"pred_{v}")]
    val, test = score_frames(cfg, S, variants)
    cands = ["aft"] + variants
    aps = {c: val_ap(cfg, S, c, src="v1" if c == "aft" else "r2") for c in cands}
    best = max(aps, key=aps.get)          # chosen on VALIDATION drive AP
    cols = cands[:]
    if "tcn" in test.columns:
        test, val = ens(test, "aft", "tcn", "ens_aft_tcn", val), ens(val, "aft", "tcn", "ens_aft_tcn", val); cols.append("ens_aft_tcn")
        if best != "aft":
            test, val = ens(test, best, "tcn", "ens_best_tcn", val), ens(val, best, "tcn", "ens_best_tcn", val); cols.append("ens_best_tcn")
    rows, summ = [], {"val_drive_ap": aps, "best_aft_by_val_ap": best}
    for c in cols:
        dv, dt_ = I.drive_table(val, [c]), I.drive_table(test, [c])
        yv, sv = dv["y"].to_numpy(), np.nan_to_num(dv[c].to_numpy().astype(float), nan=-np.inf)
        yt, st = dt_["y"].to_numpy(), np.nan_to_num(dt_[c].to_numpy().astype(float), nan=-np.inf)
        rows += [dict(threshold_type="global", **r) for r in I.tradeoff_rows(c, yv, sv, yt, st, n_boot)]
        from sklearn.metrics import average_precision_score
        tt = test["t"].to_numpy(); ee = test["event"].to_numpy(); rr = np.nan_to_num(test[c].to_numpy().astype(float))
        summ[c] = dict(test_drive_ap=float(average_precision_score(yt, np.where(np.isfinite(st), st, -1))),
                       c_index_sample=E.c_index(tt, ee, rr), td_auc=E.td_auc(tt, ee, rr))
        # C: per-family thresholds on the same column
        fv = dv.join(val.select("drive_id", "family").unique("drive_id"), on="drive_id", how="left")["family"].fill_null("?").to_numpy()
        ft = dt_.join(test.select("drive_id", "family").unique("drive_id"), on="drive_id", how="left")["family"].fill_null("?").to_numpy()
        pv, pt, big = family_oof_prob(yv, np.where(np.isfinite(sv), sv, -1e9), fv, np.where(np.isfinite(st), st, -1e9), ft)
        rows += [dict(threshold_type="per_family", **r) for r in I.tradeoff_rows(c, yv, pv, yt, pt, n_boot)]
        summ[c]["per_family_groups"] = big
        print(c, "evaluated", flush=True)
        S.write_json("round2_summary.json", summ)
    tab = pl.DataFrame(rows)
    S.write_csv("round2_results.csv", tab); S.write_json("round2_summary.json", summ)
    import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    fig, axs = plt.subplots(1, 2, figsize=(13, 4.5), sharey=True)
    for ax, tt_ in zip(axs, ("global", "per_family")):
        for m in cols:
            g = tab.filter((pl.col("model") == m) & (pl.col("threshold_type") == tt_) & (pl.col("test_fa_budget") > 0)).sort("false_alarms")
            ax.plot(g["false_alarms"], g["caught"], marker="o", label=m)
        ax.set_title(f"{tt_} thresholds"); ax.set_xlabel("false-alarm test drives"); ax.grid(alpha=.3)
    axs[0].set_ylabel("failing test drives caught"); axs[1].legend(fontsize=8)
    fig.savefig(S.p("round2_tradeoff.png"), dpi=130, bbox_inches="tight"); plt.close(fig)
    S.mark("evaluate"); return tab
