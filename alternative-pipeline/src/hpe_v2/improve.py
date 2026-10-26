"""v2 improvements, computed ONLY from saved per-row predictions in cfg.work
(no base model is retrained). Every step writes to <ROOT>/hpe_v2_improve and
a .done marker; reruns load the saved result instead of recomputing.

Inputs (cfg.work): base_{val,test}.parquet (drive_id, date, label30, t, event,
smart_rule, anomaly_if) and pred_{lgbm,hazard,aft,cox,tcn}_{val,test}.parquet
(drive_id, date, <score>; AFT also aft_pred_days), each guarded by pred_<m>.done.
"""
import json
import os

import numpy as np
import polars as pl

from . import evaluate as E

SCORES = ["aft", "cox", "tcn", "hazard", "lgbm", "anomaly_if"]
EVAL_MODELS = ["aft", "cox", "tcn", "hazard", "lgbm", "ens_aft_tcn"]
FA_BUDGETS = [10, 20, 50, 100, 200]       # false-alarm drives on the TEST set
AFT_SIGMA = 1.0                            # models.train_aft: normal dist, scale 1.0
Z25 = 0.6744897501960817


class Store:
    def __init__(self, root):
        self.dir = os.path.join(root, "hpe_v2_improve"); os.makedirs(self.dir, exist_ok=True)

    def p(self, name): return os.path.join(self.dir, name)
    def done(self, step): return os.path.exists(self.p(step + ".done"))
    def mark(self, step): open(self.p(step + ".done"), "w").close()

    def write_json(self, name, obj):
        tmp = self.p(name + ".tmp")
        with open(tmp, "w") as fh: json.dump(obj, fh, indent=2, default=_js)
        os.replace(tmp, self.p(name))

    def write_csv(self, name, df):
        df.write_csv(self.p(name + ".tmp")); os.replace(self.p(name + ".tmp"), self.p(name))

    def read_json(self, name): return json.load(open(self.p(name)))


def _js(o):
    if isinstance(o, (np.integer,)): return int(o)
    if isinstance(o, (np.floating,)): return float(o)
    if isinstance(o, np.ndarray): return o.tolist()
    return str(o)


# ---------- loading ----------
def load_rows(work, split):
    df = pl.read_parquet(os.path.join(work, f"base_{split}.parquet"))
    for m in ["lgbm", "hazard", "aft", "cox", "tcn"]:
        p = os.path.join(work, f"pred_{m}_{split}.parquet")
        if os.path.exists(p) and os.path.exists(os.path.join(work, f"pred_{m}.done")):
            df = df.join(pl.read_parquet(p), on=["drive_id", "date"], how="left")
        else:
            print(f"[{split}] pred_{m} missing - skipped", flush=True)
    if "aft" in df.columns and "tcn" in df.columns:   # identical to pipeline.step_evaluate
        ref = df if split == "val" else load_rows(work, "val")   # ranks vs VALIDATION only
        df = E.rank_ens(df, ref, "aft", "tcn", "ens_aft_tcn")
    return df


def drive_table(rows, cols):
    cols = [c for c in cols if c in rows.columns]
    return rows.group_by("drive_id").agg([pl.col(c).max() for c in cols] + [pl.col("label30").max().alias("y")]).sort("drive_id")


# ---------- operating points ----------
def thr_for_fp(y, s, k):
    """Lowest threshold with at most k negatives flagged (s >= thr)."""
    neg = np.sort(s[(y == 0) & np.isfinite(s)])[::-1]
    if k >= len(neg): return -np.inf
    return float(np.nextafter(neg[int(k)], np.inf))


def op_point(yt, st, thr, n_boot=0):
    st = np.where(np.isfinite(st), st, -np.inf)
    tp, fp, fn = E.counts(yt, st, thr)
    out = dict(threshold=float(thr), caught=tp, false_alarms=fp, n_failing=int(yt.sum()),
               precision=tp / (tp + fp) if tp + fp else None, recall=tp / (tp + fn) if tp + fn else None)
    if n_boot:
        out["precision_ci"] = E.boot_ci(yt, st, thr, n_boot)[0]
    return out


def scale_budget(b, yv, yt):
    """Test false-alarm budget -> allowed validation false positives.
    CLEAN RUN: scaled by the number of test DRIVES (label-free), not by the
    number of healthy test drives, which needs the test labels."""
    return b * int((yv == 0).sum()) / max(1, len(yt))


def tradeoff_rows(name, yv, sv, yt, st, n_boot):
    rows = []
    for b in FA_BUDGETS:
        kv = scale_budget(b, yv, yt)
        thr = thr_for_fp(yv, sv, int(np.floor(kv)))
        r = op_point(yt, st, thr, n_boot)
        rows.append(dict(model=name, test_fa_budget=b, val_fp_allowed=int(np.floor(kv)), **{k: v for k, v in r.items() if k != "precision_ci"},
                         prec_lo=(r.get("precision_ci") or [None, None])[0], prec_hi=(r.get("precision_ci") or [None, None])[1]))
    thr = E.thr_for_recall(yv, np.where(np.isfinite(sv), sv, -np.inf), 0.087)
    r = op_point(yt, st, thr, n_boot)
    rows.append(dict(model=name, test_fa_budget=-1, val_fp_allowed=None, **{k: v for k, v in r.items() if k != "precision_ci"},
                     prec_lo=(r.get("precision_ci") or [None, None])[0], prec_hi=(r.get("precision_ci") or [None, None])[1]))
    return rows


def _plot_tradeoff(tab, path, title):
    import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(7, 4.5))
    for m in tab["model"].unique(maintain_order=True).to_list():
        g = tab.filter((pl.col("model") == m) & (pl.col("test_fa_budget") > 0)).sort("false_alarms")
        ax.plot(g["false_alarms"], g["caught"], marker="o", label=m)
    ax.set_xlabel("false-alarm drives on test (thresholds chosen on validation)"); ax.set_ylabel("failing test drives caught")
    ax.set_title(title); ax.grid(alpha=.3); ax.legend(fontsize=8)
    fig.savefig(path, dpi=130, bbox_inches="tight"); plt.close(fig)


def step_tradeoff(cfg, st_, n_boot=1000):
    if st_.done("tradeoff"):
        print("tradeoff already done"); return pl.read_csv(st_.p("tradeoff.csv"))
    val, test = load_rows(cfg.work, "val"), load_rows(cfg.work, "test")
    models = [m for m in EVAL_MODELS if m in test.columns]
    dv, dt_ = drive_table(val, models), drive_table(test, models)
    yv, yt = dv["y"].to_numpy(), dt_["y"].to_numpy()
    rows = []
    for m in models:
        sv = np.nan_to_num(dv[m].to_numpy().astype(float), nan=-np.inf)
        stt = np.nan_to_num(dt_[m].to_numpy().astype(float), nan=-np.inf)
        rows += tradeoff_rows(m, yv, sv, yt, stt, n_boot)
        print(m, "done", flush=True)
    tab = pl.DataFrame(rows)
    st_.write_csv("tradeoff.csv", tab)
    st_.write_json("tradeoff_meta.json", dict(
        val_drives=len(yv), val_failing=int(yv.sum()), val_healthy=int((yv == 0).sum()),
        test_drives=len(yt), test_failing=int(yt.sum()), test_healthy=int((yt == 0).sum()),
        budget_scaling="val_fp_allowed = floor(test_budget * val_healthy / test_healthy); threshold = lowest score with at most that many healthy validation drives flagged",
        main_point="test_fa_budget = -1 is the original operating point (8.7% recall on validation)"))
    _plot_tradeoff(tab, st_.p("tradeoff.png"), "Recall vs false alarms (v2 models)")
    st_.mark("tradeoff"); return tab


# ---------- stacking ----------
def _rank_to(ref, x):
    ref = np.sort(ref[np.isfinite(ref)])
    out = np.searchsorted(ref, np.where(np.isfinite(x), x, -np.inf), side="right") / max(1, len(ref))
    return out


def stack_features(d, ref, cols):
    X = []
    for c in cols:
        x = d[c].to_numpy().astype(float)
        miss = ~np.isfinite(x)
        X += [_rank_to(ref[c], x), miss.astype(float)]
    return np.column_stack(X)


def step_stack(cfg, st_, n_boot=1000, folds=5):
    from sklearn.linear_model import LogisticRegression
    from sklearn.model_selection import StratifiedKFold
    if st_.done("stack"):
        print("stack already done"); return pl.read_csv(st_.p("stack_compare.csv"))
    val, test = load_rows(cfg.work, "val"), load_rows(cfg.work, "test")
    cols = [c for c in SCORES if c in test.columns]
    keep = cols + (["ens_aft_tcn"] if "ens_aft_tcn" in test.columns else [])
    dv, dt_ = drive_table(val, keep), drive_table(test, keep)
    yv, yt = dv["y"].to_numpy(), dt_["y"].to_numpy()
    ref = {c: dv[c].to_numpy().astype(float) for c in cols}
    Xv, Xt = stack_features(dv, ref, cols), stack_features(dt_, ref, cols)
    mk = lambda: LogisticRegression(C=1.0, class_weight="balanced", max_iter=2000)
    # one row per drive, so stratified K-fold over rows == grouped by drive
    oof = np.zeros(len(yv))
    for tr, te in StratifiedKFold(folds, shuffle=True, random_state=42).split(Xv, yv):
        # rank features use the full-val reference; labels never leak (ranks are label-free)
        oof[te] = mk().fit(Xv[tr], yv[tr]).decision_function(Xv[te])
    full = mk().fit(Xv, yv)
    stt = full.decision_function(Xt)
    # out-of-fold scores come from 5 slightly different models; thresholds chosen on them
    coefs = dict(zip([f"{c}{s}" for c in cols for s in ("_rank", "_missing")], full.coef_[0].tolist()))
    rows = tradeoff_rows("stacked_logreg", yv, oof, yt, stt, n_boot)
    if "ens_aft_tcn" in dv.columns:
        rows += tradeoff_rows("ens_aft_tcn", yv, np.nan_to_num(dv["ens_aft_tcn"].to_numpy().astype(float), nan=-np.inf),
                              yt, np.nan_to_num(dt_["ens_aft_tcn"].to_numpy().astype(float), nan=-np.inf), n_boot)
    if "aft" in dv.columns:
        rows += tradeoff_rows("aft", yv, np.nan_to_num(dv["aft"].to_numpy().astype(float), nan=-np.inf),
                              yt, np.nan_to_num(dt_["aft"].to_numpy().astype(float), nan=-np.inf), n_boot)
    from sklearn.metrics import average_precision_score
    tab = pl.DataFrame(rows)
    st_.write_csv("stack_compare.csv", tab)
    st_.write_json("stack_meta.json", dict(
        inputs=cols, coefficients=coefs, folds=folds, oof_val_ap=float(average_precision_score(yv, oof)),
        test_ap_stacked=float(average_precision_score(yt, stt)),
        test_ap_ens=float(average_precision_score(yt, np.nan_to_num(dt_["ens_aft_tcn"].to_numpy().astype(float), nan=-1))) if "ens_aft_tcn" in dt_.columns else None,
        method="per-drive max score -> rank within validation distribution + missing flag -> logistic regression (balanced). Validation thresholds use 5-fold out-of-fold scores; test uses a model refit on all validation drives."))
    pl.DataFrame({"drive_id": dt_["drive_id"], "stack": stt, "y": yt}).write_parquet(st_.p("stack_test_scores.parquet"))
    _plot_tradeoff(tab, st_.p("stack_tradeoff.png"), "Stacked meta-model vs AFT+TCN average")
    st_.mark("stack"); return tab


# ---------- time-to-failure windows ----------
def first_alerts(rows, col, thr):
    """First test-window row per drive with score >= thr."""
    return (rows.filter(pl.col(col) >= thr).sort("date").group_by("drive_id").first())


def aft_windows(pred_T, resid_q=None):
    """pred_T = AFT predicted survival time in the +1 shifted units used in training.
    Model-based: log T ~ N(log pred, 1) -> median pred, IQR pred*exp(+-0.674).
    Recalibrated: quantiles of validation residuals log(t+1) - log(pred) (q25, q50, q75)."""
    lp = np.log(np.maximum(pred_T, 1e-6))
    if resid_q is None:
        q = (-Z25 * AFT_SIGMA, 0.0, Z25 * AFT_SIGMA)
    else:
        q = resid_q
    return [np.exp(lp + a) - 1.0 for a in q]


def _calib(alerts, q):
    t = alerts["t"].to_numpy().astype(float)
    lo, med, hi = q
    inside = (t >= lo) & (t <= hi)
    return dict(n=len(t), coverage_25_75=float(inside.mean()) if len(t) else None,
                mae_median_days=float(np.abs(med - t).mean()) if len(t) else None,
                median_abs_err_days=float(np.median(np.abs(med - t))) if len(t) else None,
                median_actual_days=float(np.median(t)) if len(t) else None,
                median_pred_days=float(np.median(med)) if len(t) else None)


def step_windows(cfg, st_):
    if st_.done("windows"):
        print("windows already done"); return st_.read_json("windows.json")
    val, test = load_rows(cfg.work, "val"), load_rows(cfg.work, "test")
    if "aft_pred_days" not in test.columns:
        raise RuntimeError("needs pred_aft (aft_pred_days)")
    dv = drive_table(val, ["aft"])
    thr = float(E.thr_for_recall(dv["y"].to_numpy(), np.nan_to_num(dv["aft"].to_numpy().astype(float), nan=-np.inf), 0.087))
    out = {"aft_threshold_main": thr, "notes": "Alert = first day a drive's AFT score crosses the main validation threshold. "
           "Only failing drives with a recorded failure (event==1) are evaluated; t = actual days from the alert day to failure."}
    # residual quantiles from validation failing-drive alerts (also from rows with label30==1 for a bigger sample)
    va = first_alerts(val, "aft", thr).filter((pl.col("event") == 1) & (pl.col("label30") == 1))
    vall = val.filter((pl.col("event") == 1) & (pl.col("label30") == 1))
    def resid(df):
        return np.log(df["t"].to_numpy().astype(float) + 1) - np.log(np.maximum(df["aft_pred_days"].to_numpy().astype(float), 1e-6))
    src = va if va.height >= 30 else vall
    rq = tuple(float(np.quantile(resid(src), q)) for q in (0.25, 0.5, 0.75)) if src.height else None
    out["recal_source"] = "validation first alerts" if va.height >= 30 else "all validation failing rows (too few alerts)"
    out["recal_n"], out["recal_resid_quantiles"] = src.height, rq
    ta = first_alerts(test, "aft", thr).filter((pl.col("event") == 1) & (pl.col("label30") == 1))
    P = ta["aft_pred_days"].to_numpy().astype(float)
    out["test_model_based"] = _calib(ta, aft_windows(P))
    if rq: out["test_recalibrated"] = _calib(ta, aft_windows(P, rq))
    # also over all failing test rows (every day of a failing drive in the window)
    tall = test.filter((pl.col("event") == 1) & (pl.col("label30") == 1))
    Pall = tall["aft_pred_days"].to_numpy().astype(float)
    out["test_all_failing_rows_model_based"] = _calib(tall, aft_windows(Pall))
    if rq: out["test_all_failing_rows_recalibrated"] = _calib(tall, aft_windows(Pall, rq))
    lo, med, hi = aft_windows(P, rq) if rq else aft_windows(P)
    st_.write_csv("windows_test_alerts.csv", ta.select("drive_id", "date", "t", "aft", "aft_pred_days").with_columns(
        pl.Series("pred_median_days", med), pl.Series("pred_q25_days", lo), pl.Series("pred_q75_days", hi)))
    out["cox"] = "not computed: Cox gives relative risk only; a time window needs a baseline hazard estimated from training rows, which this notebook does not reload."
    st_.write_json("windows.json", out)
    import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(5.5, 5))
    t = ta["t"].to_numpy()
    ax.errorbar(t, med, yerr=[np.maximum(med - lo, 0), np.maximum(hi - med, 0)], fmt="o", ms=3, alpha=.5)
    m = max(1, float(np.nanmax(np.r_[t, hi])) if len(t) else 1)
    ax.plot([0, m], [0, m], "k--", lw=1); ax.set_xlabel("actual days to failure (from first alert)")
    ax.set_ylabel("predicted median and 25-75% window"); ax.set_title("AFT time-to-failure window (test, caught drives)")
    fig.savefig(st_.p("windows.png"), dpi=130, bbox_inches="tight"); plt.close(fig)
    st_.mark("windows"); return out


# ---------- agent replay with windows ----------
def agent_frame(cfg):
    """Same risk as agent.run_replay: val-rank average of AFT and TCN, isotonic on validation."""
    from . import agent as A
    val, test = load_rows(cfg.work, "val"), load_rows(cfg.work, "test")
    have = [c for c in ("aft", "tcn") if c in test.columns]
    def score(df):
        parts = []
        for c in have:
            ref = np.sort(np.nan_to_num(val[c].to_numpy().astype(float)))
            parts.append(np.searchsorted(ref, np.nan_to_num(df[c].to_numpy().astype(float))) / len(ref))
        return np.mean(parts, 0)
    iso = A.calibrator(score(val), val["label30"].to_numpy())
    both = pl.concat([val.select("drive_id", "date"), test.select("drive_id", "date")]).unique()
    conf = A.confidence(both).select("drive_id", "date", "conf")
    frame = test.select("drive_id", "date", "label30", "t", "event", "aft_pred_days").with_columns(
        pl.Series("p", iso.predict(score(test)))).join(conf, on=["drive_id", "date"], how="left").with_columns(pl.col("conf").fill_null(0.0))
    return frame, have


def step_agent(cfg, st_, approve_after_days=1):
    from . import agent as A
    if st_.done("agent"):
        print("agent already done"); return pl.read_csv(st_.p("agent_variants.csv"))
    win = st_.read_json("windows.json")
    rq = win.get("recal_resid_quantiles")
    frame, have = agent_frame(cfg)
    P = frame["aft_pred_days"].to_numpy().astype(float)
    lo, med, hi = aft_windows(P, tuple(rq)) if rq else aft_windows(P)
    pol = A.Policy()
    cordon_p = pol.p_thresholds["cordon"]
    variants = {
        "current (ttf = raw AFT prediction)": dict(ttf=P),
        "window median (recalibrated)": dict(ttf=med),
        "window median + gate (warn only if q25 > 30 days)": dict(ttf=med, gate=lo > 30),
        "window conservative (drain only if q75 <= 7 days) + gate": dict(ttf=hi, gate=lo > 30),
    }
    res = st_.read_json("agent_variants.json") if os.path.exists(st_.p("agent_variants.json")) else {}
    for name, v in variants.items():
        if name in res:
            print("agent variant already done:", name); continue
        p = frame["p"].to_numpy().astype(float)
        if "gate" in v:
            p = np.where(v["gate"], np.minimum(p, np.nextafter(cordon_p, 0)), p)
        f = frame.select("drive_id", "date", "label30", "t", "event", "conf").with_columns(
            pl.Series("p", p), pl.Series("ttf", np.asarray(v["ttf"], float)))
        s = A.simulate(f, A.Policy(), approve_after_days)["summary"]
        res[name] = dict(failures_preempted=s["failures_preempted"], failures_any_action=s["failures_any_action"],
                         false_actions_cordon_or_stronger=s["false_actions_cordon_or_stronger"],
                         actions=s["actions"], executed_drastic=s["executed_drastic"],
                         cost_total=s["placeholder_cost"]["total"], cost_do_nothing=s["placeholder_cost"]["do_nothing"],
                         failing_drives=s["failing_drives"])
        st_.write_json("agent_variants.json", res); print(name, res[name], flush=True)
    rows = [dict(variant=k, preempted=v["failures_preempted"], any_action=v["failures_any_action"],
                 false_actions=v["false_actions_cordon_or_stronger"], drains=v["actions"]["drain"],
                 migrates=v["actions"]["migrate"], cordons=v["actions"]["cordon"],
                 cost=v["cost_total"], do_nothing=v["cost_do_nothing"]) for k, v in res.items()]
    tab = pl.DataFrame(rows); st_.write_csv("agent_variants.csv", tab)
    st_.write_json("agent_meta.json", dict(risk_source="+".join(have), cost_table_is_placeholder=True,
                                           approve_after_days=approve_after_days, policy="agent.Policy() defaults"))
    st_.mark("agent"); return tab
