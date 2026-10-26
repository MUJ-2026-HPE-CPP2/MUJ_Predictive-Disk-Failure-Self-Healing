"""Step 5 (computed early so it can feed the models): one isolation forest
per drive family, fitted on healthy training rows only."""
import os

import numpy as np
import polars as pl
from sklearn.ensemble import IsolationForest

IF_COLS = ([f"smart_{i}_raw" for i in (5, 187, 188, 197, 198, 199)]
           + [f"s{i}_d30" for i in (5, 187, 188, 197, 198, 199)] + ["age_days"])


def _x(df):
    return np.nan_to_num(np.log1p(np.clip(df.select(IF_COLS).to_numpy().astype(np.float32), 0, None)))


def fit_score(cfg, load, families=None):
    """families: optional drive_id->family frame that replaces the feature
    parquet's family column (clean run: features.train_families)."""
    if families is not None:
        _load = load
        def load(cfg, split):
            return _load(cfg, split).drop("family").join(families, on="drive_id", how="left")
    paths = {s: cfg.p(f"anomaly_{s}.parquet") for s in ("train", "val", "test")}
    if all(os.path.exists(p) for p in paths.values()):
        return cfg.p("anomaly_{split}.parquet")
    tr = load(cfg, "train")
    rng = np.random.default_rng(cfg.seed)
    forests = {}
    for fam, g in tr.filter(pl.col("label30") == 0).group_by("family"):
        fam = fam[0]
        x = _x(g)
        if len(x) > 50000:
            x = x[rng.choice(len(x), 50000, replace=False)]
        forests[fam] = IsolationForest(n_estimators=cfg.iforest_trees, max_samples=256,
                                       random_state=cfg.seed, n_jobs=-1).fit(x)
    for s, path in paths.items():
        df = tr if s == "train" else load(cfg, s)
        out = []
        for fam, g in df.group_by("family"):
            f = forests.get(fam[0])
            sc = -f.score_samples(_x(g)) if f is not None else np.full(g.height, np.nan)
            out.append(g.select("drive_id", "date").with_columns(pl.Series("anomaly_if", sc.astype(np.float32))))
        pl.concat(out).write_parquet(path + ".tmp"); os.replace(path + ".tmp", path)
    return cfg.p("anomaly_{split}.parquet")
