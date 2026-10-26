"""Run settings for the v2 approach. Dates mirror configs/model.yaml in the
original repo (train_end 2026-04-15 with a 30-day purge => last training
row 2026-03-16; validation 2026-04-16..05-10; test 2026-05-11..05-31)."""
import datetime as dt
import os


class Cfg:
    def __init__(self, smoke=False, root="/content/drive/MyDrive/HPE_v2", local_root="/content", feat_root=None):
        self.smoke = smoke
        self.base_url = "https://f001.backblazeb2.com/file/Backblaze-Hard-Drive-Data"
        self.quarters = ["Q1_2026", "Q2_2026"]
        self.work = os.path.join(root, "hpe_v2_work" + ("_smoke" if smoke else ""))
        self.out = os.path.join(root, "hpe_v2_outputs" + ("_smoke" if smoke else ""))
        # raw zips + CSV extraction stay on fast local disk (not Drive)
        self.raw = os.path.join(local_root, "hpe_v2_raw")
        self.legacy_work = os.path.join(local_root, "hpe_v2_work" + ("_smoke" if smoke else ""))
        self.months = [f"2026-{m:02d}" for m in range(1, 7)]
        self.train_row_cap_xgb = 30000 if smoke else 1_500_000
        self.data_start = dt.date(2026, 1, 1)
        self.data_end = dt.date(2026, 6, 30)
        self.horizon = 30
        self.train_end_cfg = dt.date(2026, 4, 15)
        self.train_last = self.train_end_cfg - dt.timedelta(days=self.horizon)  # 2026-03-16
        self.val_start, self.val_end = dt.date(2026, 4, 16), dt.date(2026, 5, 10)
        self.test_start, self.test_end = dt.date(2026, 5, 11), dt.date(2026, 5, 31)
        # LEAK FIX (2026-10-26): last day whose failure information may enter a
        # split's survival target (t, event) and its train-row sampling. Matches
        # the original repo's survival_bounds: train_last + horizon = 2026-04-15.
        # Validation (early stopping / thresholds / calibration only): val_end + horizon.
        # Test rows are evaluation only and keep their full targets (None = unbounded).
        self.surv_bound = {"train": self.train_end_cfg,
                           "val": self.val_end + dt.timedelta(days=self.horizon),   # 2026-06-09
                           "test": None}
        # features are read from <feat_root>/feat (default: this run's work dir);
        # lets the leak-fix rerun reuse the existing feature parquet read-only
        self.feat_root = feat_root
        self.n_buckets = 4 if smoke else 64           # drive-hash batches
        self.smoke_keep_per_mille = 20                # SMOKE: keep ~2% of drives
        self.neg_every = 7                            # keep ~1 in 7 healthy train rows
        self.near_fail_days = 60                      # keep every row this close to a failure
        self.seed = 42
        self.seq_len = 30
        self.seq_epochs = 2 if smoke else 6
        self.seq_steps = 50 if smoke else 1500
        self.boost_rounds = 60 if smoke else 1500
        self.iforest_trees = 25 if smoke else 60
        self.n_boot = 200 if smoke else 2000
        for d in (self.work, self.out, self.raw):
            os.makedirs(d, exist_ok=True)

    def p(self, *parts):
        return os.path.join(self.work, *parts)

    def feat(self, *parts):
        return os.path.join(self.feat_root or self.work, "feat", *parts)
