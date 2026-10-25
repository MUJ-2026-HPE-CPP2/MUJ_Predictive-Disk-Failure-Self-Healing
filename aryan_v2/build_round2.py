"""Builds HPE_v2_round2.ipynb (cohort features, full-data AFT, per-family thresholds)."""
import nbformat as nbf
nb = nbf.v4.new_notebook(); C = nb.cells
md = lambda s: C.append(nbf.v4.new_markdown_cell(s)); code = lambda s: C.append(nbf.v4.new_code_cell(s))
md("""# HPE v2, round 2 (Aryan Rastogi)
* **A.** Cohort features: each drive compared with drives of the same model on the same day (z-score, difference from the cohort mean, share of the cohort above zero for SMART 5/187/188/197/198 and their 30-day changes), plus the model's failure rate from **training data only**. AFT is retrained with the same settings and the same 1.5M-row cap as v1, for a fair ablation.
* **B.** Full-data AFT: base features with no row cap, and base+cohort with no cap **only if A beat v1 AFT on validation**.
* **C.** Per-family thresholds: an isotonic calibration per drive family (families with at least 15 failing validation drives get their own, the rest are pooled), using out-of-fold scores on validation, then one global validation false-alarm budget.
* **D.** Everything is evaluated like `evaluate.py`: per-drive max score, thresholds from validation, budgets of 10/20/50/100/200 test false alarms, bootstrap ranges, AP, c-index. The best new AFT (by **validation** AP) is also re-ensembled with the TCN.

Reads `MyDrive/HPE_v2/hpe_v2_work`, writes `MyDrive/HPE_v2/hpe_v2_round2`. Every step has a `.done` marker, and training checkpoints every 100 rounds, so a rerun after a disconnect resumes.""")
code("""import os
try:
    from google.colab import drive
    if not os.path.exists('/content/drive/MyDrive'): drive.mount('/content/drive')
except ImportError:
    print('not in Colab')
ROOT = '/content/drive/MyDrive/HPE_v2'
!pip -q install "polars==2.0.0" "pyarrow==26.0.0" "lightgbm==4.7.0" "xgboost==3.4.1" "scikit-learn==1.9.1"
!nvidia-smi --query-gpu=name,memory.total --format=csv
import polars; print('polars', polars.__version__)""")
code("import os; os.makedirs('/content/src/hpe_v2', exist_ok=True); open('/content/src/hpe_v2/__init__.py','w').close()")
for f in ["config", "ingest", "features", "models", "evaluate", "agent", "improve", "round2"]:
    code(f"%%writefile /content/src/hpe_v2/{f}.py\n" + open(f"src/hpe_v2/{f}.py").read())
code("""import sys, json; sys.path.insert(0, '/content/src')
import polars as pl; pl.Config.set_tbl_cols(-1); pl.Config.set_tbl_rows(80)
from IPython.display import display, Image
from hpe_v2.config import Cfg
from hpe_v2 import round2 as R, models as M
cfg = Cfg(smoke=False, root=ROOT); S = R.Store(ROOT)
print('GPU for XGBoost:', M.gpu_ok(), '| boost rounds', cfg.boost_rounds, '| cap', cfg.train_row_cap_xgb)
print('reads', cfg.work, '\\nwrites', S.dir)
print('round2 markers:', sorted(f for f in os.listdir(S.dir) if f.endswith('.done')))""")
md("## A1. Cohort features")
code("""R.step_cohort(cfg, S); display(pl.read_csv(S.p('model_fail_rate_train.csv')).head(15))""")
md("## A2. AFT with base and cohort features, 1.5M-row cap (the ablation)")
code("""R.train_variant(cfg, S, 'aft_cohort_cap'); R.predict_variant(cfg, S, 'aft_cohort_cap')
helped = R.cohort_helped(cfg, S); print(json.load(open(S.p('ablation_val.json'))))""")
md("## B. Full-data AFT (no row cap)")
code("""R.train_variant(cfg, S, 'aft_full'); R.predict_variant(cfg, S, 'aft_full')
print(json.load(open(S.p('train_aft_full.json')))['rows'], 'training rows')""")
code("""if json.load(open(S.p('ablation_val.json')))['cohort_helped']:
    R.train_variant(cfg, S, 'aft_cohort_full'); R.predict_variant(cfg, S, 'aft_cohort_full')
else:
    print('cohort features did not help on validation - skipping aft_cohort_full')""")
md("## C + D. Evaluation: global vs per-family thresholds")
code("""tab = R.step_evaluate(cfg, S, n_boot=2000)
print(json.dumps(json.load(open(S.p('round2_summary.json'))), indent=1))
display(tab.select('threshold_type','model','test_fa_budget','caught','false_alarms','precision','prec_lo','prec_hi','recall'))
display(Image(S.p('round2_tradeoff.png')))""")
code("""print('saved:'); [print(' ', f, os.path.getsize(S.p(f))) for f in sorted(os.listdir(S.dir))]""")
nbf.validate(nb); nbf.write(nb, "HPE_v2_round2.ipynb"); print(len(C), "cells")
