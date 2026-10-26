"""Synthetic end-to-end test; a plain folder stands in for the Drive mount."""
import sys; sys.path.insert(0, "/workspace/HPE_v2/src")
from hpe_v2.config import Cfg
from hpe_v2 import pipeline as P
cfg = Cfg(smoke=True, root="/workspace/localrun/mock_drive/HPE_v2", local_root="/workspace/localrun/local")
cfg.smoke_keep_per_mille = 1000
steps = sys.argv[1].split(",") if len(sys.argv) > 1 else ["ingest", "features"] + P.MODEL_STEPS + ["evaluate"]
drives = P.step_ingest(cfg, csv_dir="/workspace/synth")
an = P.step_features(cfg, drives) if "features" in steps else cfg.p("anomaly_{split}.parquet")
for m in ["lgbm", "hazard", "aft", "cox"]:
    if m in steps: P.step_model(cfg, an, m)
if "tcn" in steps: P.step_tcn(cfg, drives)
if "teammate" in steps: P.step_teammate(cfg, an)
if "evaluate" in steps:
    t, r = P.step_evaluate(cfg, dict(precision=0.486, recall=0.087)); print(t.select("model", "test_precision", "test_recall", "drive_AP"))
