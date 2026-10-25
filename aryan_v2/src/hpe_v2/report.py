"""Read-only summaries for the presentation notebook: everything comes from
files already saved in cfg.work / cfg.out, nothing is retrained."""
import glob
import json
import os
import re

import polars as pl

from . import features


def data_summary(cfg):
    d = pl.read_parquet(cfg.p("drives.parquet"))
    months = []
    for f in sorted(glob.glob(cfg.p("daily", "*.parquet"))):
        months.append(dict(month=os.path.basename(f)[:7], rows=pl.scan_parquet(f).select(pl.len()).collect().item()))
    m = pl.DataFrame(months)
    s = dict(drives=d.height, failed_drives=int(d["fail_date"].is_not_null().sum()),
             ssd_flagged_drives=int(d["is_ssd"].sum()), drive_models=int(d["model"].n_unique()),
             families=int(d["family"].n_unique()), total_rows=int(m["rows"].sum()) if m.height else 0,
             first_day=str(d["first_date"].min()), last_day=str(d["last_date"].max()))
    fam = (d.group_by("family").agg(pl.len().alias("drives"), pl.col("fail_date").is_not_null().sum().alias("failed"))
           .sort("drives", descending=True))
    return s, m, fam


def splits(cfg):
    rows = [("train", cfg.data_start, cfg.train_last, f"purged {cfg.horizon} days before {cfg.train_end_cfg}"),
            ("purge gap", cfg.train_last, cfg.val_start, "no rows used"),
            ("validation", cfg.val_start, cfg.val_end, "early stopping, thresholds, calibration"),
            ("test", cfg.test_start, cfg.test_end, "reported numbers only"),
            ("label look-ahead", cfg.test_end, cfg.data_end, "only to know if test drives failed"),
            ("sealed Q3", "2026-07-01", "", "never read")]
    out = pl.DataFrame([dict(part=a, start=str(b), end=str(c), use=e) for a, b, c, e in rows])
    counts = {}
    for s in ("train", "val", "test"):
        files = glob.glob(cfg.p("feat", s, "*.parquet"))
        if files:
            t = pl.scan_parquet(files).select(pl.len(), pl.col("drive_id").n_unique(), pl.col("label30").sum()).collect()
            counts[s] = dict(rows=t[0, 0], drives=t[0, 1], positive_rows=int(t[0, 2]))
    return out, counts


def feature_summary(cfg):
    f = glob.glob(cfg.p("feat", "val", "*.parquet"))[0]
    cols = [c for c in pl.read_parquet_schema(f) if c not in features.META and c != "smart_rule"]
    groups = {}
    for c in cols:
        m = re.match(r"(s\d+)_", c)
        k = f"SMART {m.group(1)[1:]} history" if m else ("anomaly" if "anomaly" in c or c == "iforest" else "raw SMART values + drive identity")
        groups.setdefault(k, []).append(c)
    an = cfg.p("anomaly_val.parquet")
    if os.path.exists(an):
        groups.setdefault("anomaly", []).extend([c for c in pl.read_parquet_schema(an) if c not in ("drive_id", "date")])
    return pl.DataFrame([dict(group=k, n=len(v), examples=", ".join(v[:6]) + (" ..." if len(v) > 6 else ""))
                         for k, v in sorted(groups.items())]), len(cols)


def _lgb(path, top=8):
    import lightgbm as lgb
    b = lgb.Booster(model_file=path)
    imp = sorted(zip(b.feature_name(), b.feature_importance("gain")), key=lambda x: -x[1])[:top]
    return dict(trees=b.num_trees() // max(1, b.num_model_per_iteration()), features=b.num_feature(),
                top_features_by_gain=[n for n, _ in imp])


def _xgb(path, top=8):
    import xgboost as xgb
    b = xgb.Booster(); b.load_model(path)
    sc = b.get_score(importance_type="gain")
    return dict(rounds=b.num_boosted_rounds(), best_iteration=b.attributes().get("best_iteration"),
                top_features_by_gain=sorted(sc, key=lambda k: -sc[k])[:top])


def training_summary(cfg):
    out = {}
    for name, f, fn in [("lgbm", "lgbm.txt", _lgb), ("hazard", "hazard.txt", _lgb), ("aft", "aft.json", _xgb),
                        ("cox", "cox.json", _xgb), ("teammate stage 1", "teammate_s1.txt", _lgb),
                        ("teammate stage 2", "teammate_s2.txt", _lgb)]:
        p = cfg.p(f)
        out[name] = fn(p) if os.path.exists(p) else "not trained yet"
    ck = cfg.p("tcn_ckpt.pt")
    if os.path.exists(ck):
        import torch
        st = torch.load(ck, map_location="cpu", weights_only=False)
        out["tcn"] = dict(epochs_done=st["epoch"] + 1, best_val_row_ap=round(float(st["best_ap"]), 4),
                          weights=sum(v.numel() for v in st["model"].values()))
    else:
        out["tcn"] = "saved model only (no checkpoint)" if os.path.exists(cfg.p("tcn.pt")) else "not trained yet"
    tj = cfg.p("teammate.json")
    if os.path.exists(tj):
        out["teammate two-stage report"] = json.load(open(tj))
    return out
