import glob, os, nbformat as nbf
nb = nbf.v4.new_notebook(); C = nb.cells
md = lambda s: C.append(nbf.v4.new_markdown_cell(s)); code = lambda s: C.append(nbf.v4.new_code_cell(s))
md("""# HPE CPP-2 — v2 approach: survival + sequence models (Backblaze 2026 Q1+Q2)
**What this is:** a second, independent approach to predicting disk failures 30 days ahead. Instead of one yes/no classifier, we estimate *how long each drive has left* (survival models), add a small neural network that reads each drive's last 30 days, add an anomaly score, and then choose actions (warn / cordon / migrate / drain) by cost.

**Comparable to v1:** same data (2026 Q1+Q2 only), same date splits as `configs/model.yaml` (train up to 2026-03-16 after the 30-day purge, validation 2026-04-16→05-10, test 2026-05-11→05-31), same per-drive 30-day scoring. v1 reference (run `29e33824`): 48.6% precision at 8.7% recall (54/621 caught, 57 false alarms); SMART 5/197/198>0 rule ≈70% recall at 1.09% precision. **Those numbers are quoted from the repo, not re-run here.**

**Runtime:** Colab L4 GPU, High-RAM. Set `SMOKE=True` for a 2%-of-drives dry run first. Checkpoints, models and predictions are saved to Google Drive (`MyDrive/HPE_v2`). After a disconnect, reconnect and run the setup cell, the code cells and the config cell, then any step cell: finished steps are skipped (`.done` markers), and XGBoost resumes from its last 100-round checkpoint. Raw zips and CSVs stay on local `/content/hpe_v2_raw`, and each month's CSVs are deleted once its parquet is on Drive. Checkpoints from an older run in `/content/hpe_v2_work` are copied over automatically if they still exist.""")
code("""SMOKE = True   # set False for the full run
# Steps to run, in order. Remove a name to skip it; finished steps are skipped anyway (.done markers).
RUN_STEPS = ["ingest", "features", "lgbm", "hazard", "aft", "cox", "tcn", "evaluate"]
TCN_EPOCHS = 4     # sequence-model epochs (checkpointed after each one)
USE_DRIVE = True   # checkpoints + outputs on Google Drive so a dropped runtime loses nothing
ROOT = '/content/drive/MyDrive/HPE_v2' if USE_DRIVE else '/content'
if USE_DRIVE:
    try:
        from google.colab import drive; drive.mount('/content/drive')
    except ImportError:
        print('not in Colab: using', ROOT, 'as a plain folder')
!nvidia-smi -L || echo 'no GPU'
!pip -q install "polars==2.0.0" "pyarrow==26.0.0" "lightgbm==4.7.0" "xgboost==3.4.1" "scikit-learn==1.9.1"
import polars; print('polars', polars.__version__, '(if not 2.0.0: Runtime > Restart session, then run all again)')""")
md("## 0. Code modules\nThe same code lives in `src/hpe_v2/` for the repo branch; these cells write it to disk so the notebook is self-contained.")
code("import os; os.makedirs('/content/src/hpe_v2', exist_ok=True); open('/content/src/hpe_v2/__init__.py','w').close()")
for f in ["config", "ingest", "features", "anomaly", "models", "sequence", "evaluate", "pipeline"]:
    code(f"%%writefile /content/src/hpe_v2/{f}.py\n" + open(f"src/hpe_v2/{f}.py").read())
code("""import sys; sys.path.insert(0, '/content/src')
import importlib, hpe_v2.pipeline as P
from hpe_v2.config import Cfg
cfg = Cfg(smoke=SMOKE, root=ROOT)
cfg.tcn_epochs = None if SMOKE else TCN_EPOCHS
print('work dir (Drive):', cfg.work, '| outputs:', cfg.out, '| raw zips/CSVs (local):', cfg.raw)""")
md("""## 1. Ingest
Downloads `data_Q1_2026.zip` (1.31 GB) and `data_Q2_2026.zip` (2.09 GB) from Backblaze, unzips, and keeps only date, drive, model, capacity, failure and SMART 5, 7, 9, 187, 188, 193, 194, 196, 197, 198, 199, 241, 242 (raw + normalized). One parquet per month. A drive = model + serial number. Backblaze has no HDD/SSD column, so `is_ssd` is a **name-pattern guess**.""")
code("drives = P.step_ingest(cfg)  # always run: reloads the drive table from Drive when done\nprint(drives.height, 'drives;', drives['fail_date'].is_not_null().sum(), 'failed;', drives['is_ssd'].sum(), 'flagged SSD')")
md("""## 2. Labels and per-drive history features
For every drive-day: **days until failure** (or, for drives that never fail, days until they were last seen — this is *censoring*: we only know they lasted at least that long). `label30` = fails within 30 days.
Features per key SMART attribute (5, 187, 188, 193, 197, 198, 199, 241, 242) over 7/14/30/60-day windows: change, change per day, how many times it went up, 30-day max, days since it first became non-zero; plus drive age, days observed, capacity, SSD flag and drive model (as a category).
**Leakage guard:** training only uses days up to 2026-03-16, so every training label is settled before validation starts. Training keeps every row within 60 days of a failure and ~1 in 7 other rows (weights restore the balance); validation and test keep every row.
**Anomaly score (section 5 of the plan) is computed here** so models can use it: one isolation forest per drive family, trained on healthy training rows only.""")
code("an_path = P.step_features(cfg, drives) if 'features' in RUN_STEPS else cfg.p('anomaly_{split}.parquet')")
md("""## 3. Survival models + baselines (gradient boosting)
* **XGBoost AFT** (GPU): predicts time-to-failure, handling censored drives properly. We turn it into P(fail within 30 days).
* **XGBoost Cox** (GPU): ranks drives by relative risk.
* **Discrete-time hazard** (LightGBM): probability of failing in 0–7, 8–14, 15–30 or >30 days.
* **Plain LightGBM classifier**: the same kind of model as v1, as an in-notebook baseline.
Early stopping uses validation only.""")
md("Each model has its own cell. A model's file and its val/test predictions are saved right after it finishes. AFT and Cox train on at most ~1.5M rows: all near-failure rows plus a weighted sample of healthy rows.")
for m in ["lgbm", "hazard", "aft", "cox"]:
    code(f"if '{m}' in RUN_STEPS: P.step_model(cfg, an_path, '{m}')")
md("""## 4. Sequence model (GPU)
A small dilated 1-D CNN (~60k weights) reads the last 30 days of 11 SMART raw values (log-scaled) plus a "was the drive reported that day" flag, and the drive family. Each batch has 1 failing example per 7 healthy ones (class balancing). Best epoch picked on validation.""")
code("if 'tcn' in RUN_STEPS: P.step_tcn(cfg, drives)")
md("""## 5. Anomaly score
Already computed in section 2 and used as a model input; section 6 also scores it on its own (`anomaly_if`).""")
md("""## 6. Evaluation (same rules as v1)
Per drive, test window, 30-day horizon. A drive's score is its highest daily score in the window. **All thresholds are chosen on validation, then applied to test unchanged.**
* **At ~8.7% validation recall** (v1's recall) → test precision, recall, lift with 95% bootstrap ranges.
* **False-alarm budgets** of 1/2/5/10/25 per 10k healthy drives (set on validation).
* **Tiered policy:** scores calibrated on validation, then each drive gets the action with the best expected value. ⚠️ The cost table (`evaluate.TIERS`, `LOSS_IF_FAIL`) is a **placeholder assumption**, not HPE's real costs.
* Survival metrics: C-index (on a 20k-row sample) and time-dependent AUC at 7/14/30 days.
* Baselines in the same run: SMART 5/197/198>0 rule, plain LightGBM, anomaly score alone. `ens_aft_tcn` = average rank of AFT and CNN.""")
code("""baseline = dict(precision=0.486, recall=0.087, note='v1 two-stage LightGBM run 29e33824, quoted from repo runbook, not re-run')
table, results = P.step_evaluate(cfg, baseline)  # reads saved predictions; models not yet done are skipped
import polars as pl; pl.Config.set_tbl_cols(-1); table""")
md("## 7. Results files and plots\nSaved to `MyDrive/HPE_v2/hpe_v2_outputs`: `results_table.csv`, `results.json`, `pr_curves.png`, `recall_at_budget.png`, `policy_saving.png`.")
code("""import json
from IPython.display import Image, display
for f in ['pr_curves.png', 'recall_at_budget.png', 'policy_saving.png']: display(Image(os.path.join(cfg.out, f)))
print(json.dumps(results['survival_metrics_test'], indent=1))
print(json.dumps({m: r['policy'] for m, r in results['models'].items()}, indent=1, default=str)[:3000])""")
md("**Reading the results honestly:** if no model beats v1 at the same recall, that is a valid finding — it supports the view that the precision ceiling is in the data. Q3 2026 stays sealed and is not used anywhere in this notebook.")
nbf.validate(nb); nbf.write(nb, "HPE_v2_survival_approach.ipynb"); print(len(C), "cells")
