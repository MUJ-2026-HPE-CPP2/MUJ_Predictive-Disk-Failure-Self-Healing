"""Builds HPE_v2_clean.ipynb: mount Drive, pip install, write the code, launch src/run_clean.py in the background."""
import glob, os
import nbformat as nbf
nb = nbf.v4.new_notebook(); C = nb.cells
md = lambda s: C.append(nbf.v4.new_markdown_cell(s)); code = lambda s: C.append(nbf.v4.new_code_cell(s))
md("""# HPE v2: clean rerun (Aryan Rastogi)
Everything that is fitted is refitted from scratch on the bounded, capped training sample (train rows up to 2026-03-16, failure information up to **2026-04-15**). Nothing model-derived is copied from earlier runs.

**Retrained in this run:** isolation-forest anomaly scores (train/val/test), the TCN (training plus val/test predictions), LightGBM, hazard, AFT, Cox, the teammate re-implementation, and the round-2 AFTs. The evaluation, agent replay, trade-off, stacking, windows, agent variants and round-2 evaluation are then redone on those outputs.

**Fixes on top of leak-fix v1:**
- Ensemble ranks use the validation score distribution as the reference, instead of each split's own distribution.
- Test false-alarm budgets are converted to validation false positives using the test drive count, not the number of healthy test drives (which needs the test labels).
- Drive family is taken from drives first seen up to 2026-03-16.
- `model_cats.json` is recomputed from the capped train sample.

**Inputs (read only):** `MyDrive/HPE_v2/hpe_v2_work/feat`, `.../daily` and `.../drives.parquet`. **Output:** `MyDrive/HPE_v2/hpe_v2_clean`.

`clean_comparison_wide.csv` shows the original run, leak-fix v1 and this clean run side by side, all scored by the same evaluation code.

The run happens in the background (`nohup`), so it's fine to close the tab. Re-run the Progress cell to check on it. If the runtime dies, run all cells again: finished steps are skipped.""")
code("""import os
from google.colab import drive
if not os.path.exists('/content/drive/MyDrive'): drive.mount('/content/drive')
ROOT = '/content/drive/MyDrive/HPE_v2'; OUT = ROOT + '/hpe_v2_clean'
for p in ('/hpe_v2_work/feat/train', '/hpe_v2_work/daily'):
    assert os.path.isdir(ROOT + p), 'not found: ' + ROOT + p
assert os.path.exists(ROOT + '/hpe_v2_work/drives.parquet')
!pip -q install "polars==2.0.0" "pyarrow==26.0.0" "lightgbm==4.7.0" "xgboost==3.4.1" "scikit-learn==1.9.1"
import torch; print('torch', torch.__version__, 'cuda', torch.cuda.is_available())
!nvidia-smi --query-gpu=name,memory.total --format=csv""")
code("import os; os.makedirs('/content/src/hpe_v2', exist_ok=True); open('/content/src/hpe_v2/__init__.py','w').close()")
for f in sorted(glob.glob("src/hpe_v2/*.py")):
    if f.endswith("__init__.py"): continue
    code(f"%%writefile /content/{f}\n" + open(f).read())
code("%%writefile /content/src/run_clean.py\n" + open("src/run_clean.py").read())
md("## Launch (background)")
code("""import os, subprocess, time
os.makedirs(OUT, exist_ok=True)
running = subprocess.run("pgrep -f 'python .*[r]un_clean.py'", shell=True, capture_output=True, text=True).stdout.strip()
if running: print('already running, pid', running)
else:
    os.system(f"cd /content && HPE_ROOT={ROOT} nohup python /content/src/run_clean.py >> {OUT}/run.log 2>&1 &")
    time.sleep(5); print('launched')""")
md("## Progress (re-run any time)")
code("""import json, os
print(open(OUT + '/run_status.json').read() if os.path.exists(OUT + '/run_status.json') else 'no status yet')
print('DONE' if os.path.exists(OUT + '/DONE') else 'not finished')
!tail -n 25 {OUT}/run.log""")
md("## Results (after DONE)")
code("""import os, polars as pl; pl.Config.set_tbl_cols(-1); pl.Config.set_tbl_rows(100)
print(open(OUT + '/clean_checks.json').read())
print(open(OUT + '/clean_comparison_extra.json').read()[:600])
w = pl.read_csv(OUT + '/clean_comparison_wide.csv')
cols = ['model', 'point'] + [f'{m}_{v}' for m in ('caught', 'false_alarms', 'precision', 'test_drive_ap', 'c_index_sample')
                             for v in ('old', 'leakfix_v1', 'clean')] + ['retrained_because']
display(w.select([c for c in cols if c in w.columns]))
if os.path.exists(OUT + '/clean_agent_comparison.csv'): display(pl.read_csv(OUT + '/clean_agent_comparison.csv'))""")
nbf.validate(nb); nbf.write(nb, "HPE_v2_clean.ipynb"); print(len(C), "cells")
