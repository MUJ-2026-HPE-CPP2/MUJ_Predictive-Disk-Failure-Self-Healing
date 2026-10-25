"""Builds HPE_v2_improvements.ipynb: loads saved v2 predictions only (no retraining)."""
import nbformat as nbf
nb = nbf.v4.new_notebook(); C = nb.cells
md = lambda s: C.append(nbf.v4.new_markdown_cell(s)); code = lambda s: C.append(nbf.v4.new_code_cell(s))
md("""# HPE v2: improvements on the saved models (Aryan Rastogi)
Uses only the predictions already saved on Drive (`MyDrive/HPE_v2/hpe_v2_work`). **No base model is retrained.** It covers three things:
1. **Recall vs false alarms.** Each v2 model is shown at 10/20/50/100/200 false-alarm drives, with thresholds picked on validation.
2. **Stacked meta-model.** A logistic regression combines AFT, Cox, TCN, hazard, LightGBM and the anomaly score, using cross-fitting on validation.
3. **Time-to-failure window.** Each AFT alert gets a predicted window (median and 25–75%), which is checked against actual failures. The agent is then replayed using that window.

Every step saves its results to `MyDrive/HPE_v2/hpe_v2_improve/` with a `.done` marker. A rerun after a disconnect skips the finished steps.""")
code("""import os
try:
    from google.colab import drive
    if not os.path.exists('/content/drive/MyDrive'): drive.mount('/content/drive')
except ImportError:
    print('not in Colab')
ROOT = '/content/drive/MyDrive/HPE_v2'
!pip -q install "polars==2.0.0" "pyarrow==26.0.0" "lightgbm==4.7.0" "xgboost==3.4.1" "scikit-learn==1.9.1"
import polars; print('polars', polars.__version__)""")
code("import os; os.makedirs('/content/src/hpe_v2', exist_ok=True); open('/content/src/hpe_v2/__init__.py','w').close()")
for f in ["config", "evaluate", "agent", "improve"]:
    code(f"%%writefile /content/src/hpe_v2/{f}.py\n" + open(f"src/hpe_v2/{f}.py").read())
code("""import sys, json; sys.path.insert(0, '/content/src')
import importlib, polars as pl; pl.Config.set_tbl_cols(-1); pl.Config.set_tbl_rows(60); pl.Config.set_fmt_str_lengths(70)
from IPython.display import display, Image
from hpe_v2.config import Cfg
from hpe_v2 import improve as I; importlib.reload(I)
cfg = Cfg(smoke=False, root=ROOT); S = I.Store(ROOT)
print('reads :', cfg.work); print('writes:', S.dir)
need = [f'pred_{m}.done' for m in ['aft','cox','tcn','hazard','lgbm']] + ['base_val.parquet', 'base_test.parquet']
print({n: os.path.exists(cfg.p(n)) for n in need})
print('improve markers:', sorted(f for f in os.listdir(S.dir) if f.endswith('.done')))""")
md("""## 1. Recall vs false alarms
For each test budget B (false-alarm drives), the allowed number on validation is `floor(B × healthy validation drives / healthy test drives)`. The threshold is the lowest score that flags no more healthy validation drives than that, and it is applied unchanged to test. The row with `test_fa_budget = -1` is the original operating point (8.7% recall on validation). Precision ranges are 95% Poisson-bootstrap intervals over drives.""")
code("""tab = I.step_tradeoff(cfg, S, n_boot=1000)
print(json.dumps(json.load(open(S.p('tradeoff_meta.json'))), indent=1))
display(tab.select('model','test_fa_budget','val_fp_allowed','caught','false_alarms','precision','prec_lo','prec_hi','recall'))
display(Image(S.p('tradeoff.png')))""")
md("""## 2. Stacked meta-model
Features per drive: each model's highest score in the window, turned into its rank within the validation distribution, plus a missing flag. The meta-model is a balanced logistic regression. Validation thresholds come from 5-fold **out-of-fold** scores, so the model is never thresholded on drives it was fit on. Test scores come from a model refit on all validation drives. It is compared with the AFT+TCN average and AFT alone at the same operating points.""")
code("""st = I.step_stack(cfg, S, n_boot=1000)
print(json.dumps(json.load(open(S.p('stack_meta.json'))), indent=1))
display(st.select('model','test_fa_budget','caught','false_alarms','precision','prec_lo','prec_hi','recall'))
display(Image(S.p('stack_tradeoff.png')))""")
md("""## 3. Time-to-failure window (AFT)
The AFT model was trained with log T ~ Normal(log prediction, σ = 1), so the model-based window is the median prediction and a 25–75% interval of prediction × e^±0.674 (in days, after undoing the +1 shift). A **recalibrated** window replaces those with the 25/50/75% quantiles of validation residuals log(actual + 1) − log(prediction). It is evaluated on test drives caught at the main AFT threshold, on their first alert day. Cox has no time scale without a baseline hazard, so it is skipped.""")
code("""w = I.step_windows(cfg, S); print(json.dumps(w, indent=1, default=str))
display(Image(S.p('windows.png')))""")
md("""## 4. Agent replay using the window
The risk is the same as in the original replay: AFT+TCN validation-rank average, isotonic-calibrated on validation, using the default `Policy()`. The first variant should reproduce the original replay. The others change how the predicted time is used:
* **window median**: drain only if the recalibrated median is ≤ 7 days.
* **+ gate**: if even the early end of the window (q25) is more than 30 days away, cap the action at warn.
* **conservative**: drain only if the late end (q75) is ≤ 7 days, plus the gate.

The cost table is a **placeholder**.""")
code("""ag = I.step_agent(cfg, S, approve_after_days=1); display(ag)""")
code("""print('saved files:'); [print(' ', f, os.path.getsize(S.p(f))) for f in sorted(os.listdir(S.dir))]""")
nbf.validate(nb); nbf.write(nb, "HPE_v2_improvements.ipynb"); print(len(C), "cells")
