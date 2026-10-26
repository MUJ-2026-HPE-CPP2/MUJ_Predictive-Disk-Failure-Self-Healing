"""Step 6: per-drive evaluation comparable to the baseline (30-day horizon,
a drive counts as failing if any of its window rows has label30=1; a drive's
score is its highest daily score in the window). Thresholds are always chosen
on validation and then applied unchanged to test."""
import numpy as np
import polars as pl
from sklearn.isotonic import IsotonicRegression
from sklearn.metrics import average_precision_score, roc_auc_score

BUDGETS = [1, 2, 5, 10, 25]  # false alarms per 10k healthy drives

# PLACEHOLDER cost table: illustrative units only, NOT agreed with HPE.
LOSS_IF_FAIL = 1000.0
TIERS = {  # action: (cost of taking it, share of the failure loss it avoids)
    "warn": (1.0, 0.10),
    "cordon": (10.0, 0.40),
    "migrate": (50.0, 0.90),
    "drain": (200.0, 1.00),
}


def per_drive(scores, col):
    return (scores.group_by("drive_id")
            .agg(pl.col(col).max().alias("s"), pl.col("label30").max().alias("y"))
            .filter(pl.col("s").is_not_null()))


def counts(y, s, thr):
    f = s >= thr
    tp = int((f & (y == 1)).sum()); fp = int((f & (y == 0)).sum())
    return tp, fp, int((y == 1).sum()) - tp


def boot_ci(y, s, thr, n_boot, seed=0):
    """Poisson bootstrap over drives; only flagged or failing drives matter."""
    rng = np.random.default_rng(seed)
    f = s >= thr
    rel = f | (y == 1)
    yf, ff = y[rel] == 1, f[rel]
    base = y.mean()
    P, R, L = [], [], []
    for _ in range(n_boot):
        w = rng.poisson(1.0, rel.sum())
        tp = (w * (ff & yf)).sum(); fl = (w * ff).sum(); po = (w * yf).sum()
        if fl > 0 and po > 0:
            P.append(tp / fl); R.append(tp / po); L.append(tp / fl / base)
    q = lambda a: [float(np.percentile(a, 2.5)), float(np.percentile(a, 97.5))] if a else [None, None]
    return q(P), q(R), q(L)


def report(y, s, thr, n_boot):
    tp, fp, fn = counts(y, s, thr)
    prec = tp / (tp + fp) if tp + fp else float("nan")
    rec = tp / (tp + fn) if tp + fn else float("nan")
    pci, rci, lci = boot_ci(y, s, thr, n_boot)
    return dict(threshold=float(thr), tp=tp, fp=fp, fn=fn, n_drives=int(len(y)), n_failing=int(y.sum()),
                precision=prec, precision_ci=pci, recall=rec, recall_ci=rci,
                lift=prec / y.mean() if y.mean() > 0 else None, lift_ci=lci,
                fa_per_10k=1e4 * fp / max(1, int((y == 0).sum())))


def thr_for_recall(y, s, target):
    pos = np.sort(s[y == 1])[::-1]
    if len(pos) == 0:
        return np.inf
    k = max(1, int(np.ceil(target * len(pos))))
    return pos[min(k, len(pos)) - 1]


def thr_for_budget(y, s, budget):
    neg = np.sort(s[y == 0])[::-1]
    k = int(np.floor(budget * len(neg) / 1e4))
    return np.nextafter(neg[k], np.inf) if k < len(neg) else -np.inf


def evaluate_model(val, test, col, n_boot, target_recall=0.087):
    v, t = per_drive(val, col), per_drive(test, col)
    yv, sv = v["y"].to_numpy(), v["s"].to_numpy().astype(float)
    yt, st = t["y"].to_numpy(), t["s"].to_numpy().astype(float)
    res = {"model": col}
    res["test_drive_ap"] = float(average_precision_score(yt, st)) if yt.sum() else None
    res["test_drive_auc"] = float(roc_auc_score(yt, st)) if 0 < yt.sum() < len(yt) else None
    thr = thr_for_recall(yv, sv, target_recall)
    res["at_val_recall_8.7pct"] = report(yt, st, thr, n_boot)
    res["budgets"] = {str(b): report(yt, st, thr_for_budget(yv, sv, b), n_boot) for b in BUDGETS}
    res["policy"] = tier_policy(yv, sv, yt, st)
    return res, (yt, st)


def tier_policy(yv, sv, yt, st):
    """Calibrate drive scores to probabilities on validation (isotonic), then
    pick for every drive the action with the best expected value."""
    iso = IsotonicRegression(out_of_bounds="clip", y_min=0, y_max=1).fit(sv, yv)
    p = iso.predict(st)
    names = ["none"] + list(TIERS)
    ev = np.stack([np.zeros_like(p)] + [p * LOSS_IF_FAIL * b - c for c, b in TIERS.values()], 1)
    act = ev.argmax(1)
    cost = np.zeros_like(p)
    for i, n in enumerate(names):
        m = act == i
        c, b = TIERS.get(n, (0.0, 0.0))
        cost[m] = c + yt[m] * LOSS_IF_FAIL * (1 - b)
    do_nothing = float(yt.sum() * LOSS_IF_FAIL)
    # implied probability where each tier starts to beat doing nothing
    implied = {n: c / (LOSS_IF_FAIL * b) for n, (c, b) in TIERS.items()}
    return dict(total_cost=float(cost.sum()), do_nothing_cost=do_nothing,
                saving_pct=100 * (1 - cost.sum() / do_nothing) if do_nothing else None,
                actions={n: dict(drives=int((act == i).sum()), failing=int(yt[act == i].sum()))
                         for i, n in enumerate(names)},
                break_even_prob=implied, cost_table_is_placeholder=True)


def c_index(t, e, risk, n=20000, seed=0):
    """Harrell's C on a random row sample (higher risk should fail sooner)."""
    rng = np.random.default_rng(seed)
    idx = rng.choice(len(t), min(n, len(t)), replace=False)
    t, e, r = t[idx], e[idx], risk[idx]
    num = den = 0.0
    for i in np.where(e == 1)[0]:
        m = t > t[i]
        den += m.sum(); num += (r[i] > r[m]).sum() + 0.5 * (r[i] == r[m]).sum()
    return float(num / den) if den else None


def td_auc(t, e, risk, horizons=(7, 14, 30)):
    out = {}
    for h in horizons:
        case = (e == 1) & (t <= h)
        ctrl = t > h
        m = case | ctrl
        out[str(h)] = float(roc_auc_score(case[m], risk[m])) if case.sum() and ctrl.sum() else None
    return out


# ---------------------------------------------------------------------------
# CLEAN RUN (2026-10-26): ensemble ranks are taken against the VALIDATION score
# distribution only. Before, each split was ranked within itself
# (df[c].rank() / df.height), so the test scores were transformed with a
# mapping fitted on the test set's own (unlabelled) score distribution.
# ---------------------------------------------------------------------------
def val_rank(ref, x):
    """Share of finite validation scores <= x. NaN/None stays NaN."""
    ref = np.sort(np.asarray(ref, dtype=float)); ref = ref[np.isfinite(ref)]
    x = np.asarray(x, dtype=float)
    out = np.searchsorted(ref, np.where(np.isfinite(x), x, 0.0), side="right") / max(1, len(ref))
    return np.where(np.isfinite(x), out, np.nan)


def rank_ens(df, val, a, b, name):
    """Average of the val-referenced ranks of columns a and b (val = reference frame)."""
    ra = val_rank(val[a].to_numpy(), df[a].to_numpy())
    rb = val_rank(val[b].to_numpy(), df[b].to_numpy())
    return df.with_columns(pl.Series(name, (ra + rb) / 2.0).fill_nan(None))
