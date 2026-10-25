"""Builds HPE_v2_end_to_end.ipynb (presentation notebook; loads saved artifacts, no retraining)."""
import nbformat as nbf
nb = nbf.v4.new_notebook(); C = nb.cells
md = lambda s: C.append(nbf.v4.new_markdown_cell(s)); code = lambda s: C.append(nbf.v4.new_code_cell(s))
MODS = ["config", "ingest", "features", "anomaly", "models", "sequence", "evaluate", "pipeline", "teammate", "agent", "report"]

md("""# Predicting disk failures 30 days ahead, and acting on it — v2 end-to-end (Aryan Rastogi)
**Problem.** Backblaze publishes daily SMART telemetry for ~360k drives. The goal is to flag drives that will fail within 30 days early enough to move their data, without flooding operators with false alarms, and then decide *what to do* about each flagged drive.

**What this notebook shows, in order**
1. The data (Backblaze 2026 Q1 + Q2) and the time-based train / validation / test split.
2. The features: per-drive SMART history.
3. The v2 models: survival models (XGBoost AFT, Cox), a discrete-time hazard model, a 1-D CNN sequence model (TCN), an anomaly score, plus baselines.
4. A **fair comparison** with the teammate's two-stage LightGBM: same drives, same split, same scoring.
5. The **self-healing agent**: turns risk + predicted time-to-failure into warn / cordon / migrate / drain under guardrails, replayed day by day over the test window.

**How it runs.** Everything trained earlier is already saved on Google Drive at `MyDrive/HPE_v2`. Each step finds its `.done` marker and **loads instead of retraining**. The only new training is the teammate re-implementation (section 5, ~10–25 min, resumable). Every number shown is computed from those saved files in this run; nothing is typed in by hand except the teammate's *published* numbers, which are labelled as quoted.""")
code("""# Setup: mount Drive, install pinned versions
import os
try:
    from google.colab import drive
    if not os.path.exists('/content/drive/MyDrive'): drive.mount('/content/drive')
except ImportError:
    print('not in Colab')
ROOT = '/content/drive/MyDrive/HPE_v2'
RETRAIN_MISSING = False   # True = train any v2 model whose predictions are missing (slow); False = only show what exists
!pip -q install "polars==2.0.0" "pyarrow==26.0.0" "lightgbm==4.7.0" "xgboost==3.4.1" "scikit-learn==1.9.1" pytest
import polars; print('polars', polars.__version__)""")
md("### Code\nThe project code (`src/hpe_v2/`) is written to `/content/src` so the notebook is self-contained. These cells only write files.")
code("import os; os.makedirs('/content/src/hpe_v2', exist_ok=True); os.makedirs('/content/tests', exist_ok=True); open('/content/src/hpe_v2/__init__.py','w').close()")
for f in MODS:
    code(f"%%writefile /content/src/hpe_v2/{f}.py\n" + open(f"src/hpe_v2/{f}.py").read())
code("%%writefile /content/tests/test_agent.py\n" + open("tests/test_agent.py").read())
code("""import sys, json; sys.path.insert(0, '/content/src')
import polars as pl; pl.Config.set_tbl_cols(-1); pl.Config.set_fmt_str_lengths(80); pl.Config.set_tbl_rows(40)
from IPython.display import display, Image, Markdown
from hpe_v2.config import Cfg
from hpe_v2 import pipeline as P, report as R, agent as A
cfg = Cfg(smoke=False, root=ROOT); cfg.tcn_epochs = 4
print('work:', cfg.work, '\\noutputs:', cfg.out)
print('done markers:', sorted(f for f in os.listdir(cfg.work) if f.endswith('.done')))""")

md("""## 1. Data
Source: Backblaze Drive Stats, `data_Q1_2026.zip` + `data_Q2_2026.zip` (Jan 1 – Jun 30, 2026). One row = one drive on one day. A drive = model + serial number. Backblaze has no HDD/SSD column, so "SSD" is a guess from the model name. Q3 2026 is **sealed** and never read.""")
code("""s, months, fam = R.data_summary(cfg)
display(pl.DataFrame([s]))
display(months)
print('largest drive families:'); display(fam.head(12))
import matplotlib.pyplot as plt
fig, ax = plt.subplots(figsize=(6, 3)); ax.bar(months['month'], months['rows'] / 1e6); ax.set_ylabel('rows (millions)'); ax.set_title('Drive-days per month'); display(fig); plt.close(fig)""")
md("""## 2. Time-based split (same dates as the teammate's `configs/model.yaml`)
Training stops 30 days before 2026-04-15, so no training label depends on what happens in validation (otherwise the model could "see the future"). Validation chooses early stopping, thresholds and calibration. Test is only used for the reported numbers.""")
code("""sp, counts = R.splits(cfg); display(sp); display(pl.DataFrame([dict(split=k, **v) for k, v in counts.items()]))
print('train keeps every row within 60 days of a failure and ~1 in 7 other rows (weighted back); val/test keep every row')""")
md("""## 3. Features
For each key SMART attribute (5 reallocated sectors, 187 uncorrectable errors, 188 command timeouts, 193 load cycles, 197 pending sectors, 198 offline uncorrectable, 199 CRC errors, 241/242 LBAs written/read) over 7/14/30/60-day windows: change, change per day, number of increases, 30-day max, days since it first became non-zero. Plus raw SMART values, drive age, capacity, the SSD guess, the drive model (as a category) and an isolation-forest anomaly score per drive family.""")
code("""fs, n = R.feature_summary(cfg); print(n, 'model features'); display(fs)""")

md("""## 4. v2 models (loaded from Drive)
* **XGBoost AFT** — survival model: predicts *time to failure*, correctly using drives that never failed ("censored": we only know they lasted at least this long). Converted to P(fail within 30 days) and a predicted days-to-failure, which the agent uses.
* **XGBoost Cox** — ranks drives by relative risk.
* **Discrete-time hazard** (LightGBM) — probability of failing in 0–7, 8–14, 15–30 or >30 days.
* **TCN** — a small 1-D convolutional network that reads each drive's last 30 days of SMART values.
* **Ensemble AFT+TCN** — average rank of the two; the main v2 model.
* Baselines: SMART 5/197/198 > 0 rule, anomaly score alone, plain LightGBM on the same features.

The cells below **skip** every model whose predictions are on Drive (they print "already done").""")
code("""an = cfg.p('anomaly_{split}.parquet')
for m in ['lgbm', 'hazard', 'aft', 'cox']:
    if P._done(cfg, f'pred_{m}') or RETRAIN_MISSING: P.step_model(cfg, an, m)
    else: print(m, 'predictions missing on Drive - skipped (set RETRAIN_MISSING=True to train)')
if P._done(cfg, 'pred_tcn'): print('tcn already done')
elif RETRAIN_MISSING: P.step_tcn(cfg, P.step_ingest(cfg))
else: print('tcn predictions missing - skipped')""")
md("**Training summaries** read from the saved model files: number of trees/rounds actually kept by early stopping, and the features each model leaned on most (by gain).")
code("""ts = R.training_summary(cfg)
for k, v in ts.items(): print(f'{k}:', json.dumps(v, default=str))""")

md("""## 5. Fair comparison with the teammate's model
**Can her frozen run be loaded?** No. Her model is MLflow run `29e33824`, but the repo's own runbook (`docs/model_status_and_runbook.md`, section 8) says that run was made on a separate data machine: the repo's `mlflow/mlflow.db` ends on 2026-10-06 and holds no artifacts or report for it, and a local `make train` "will not reproduce that run; it would produce a new one". So her exact predictions are not available.

**What we do instead — re-implementation** (`src/hpe_v2/teammate.py`), following her repo code `src/models/two_stage.py` and `configs/model.yaml`:
* **Stage 1:** LightGBM, 31 leaves, learning rate 0.05, up to 1000 trees, min_child_samples 200, L2 = 10, max_delta_step 1, feature/bagging fraction 0.7/0.8; failing rows weighted by (healthy/failing)^0.5; early stopping (50 rounds) on average precision over all failing + up to 1.5M healthy validation rows.
* **Candidates:** drive-days scoring above the validation threshold that keeps 50% of failing drives.
* **Stage 2:** LightGBM (min_child_samples 50) trained only on candidate rows, with an *out-of-fold* Stage 1 score (3 folds split by drive) as an extra feature.
* **Final score:** Stage 1 score for non-candidates; threshold + (1 − threshold) × Stage 2 score for candidates.

**Differences (stated honestly):** it is trained on **our** feature table (~160 features) rather than her 246 gold-table features, with a 3M-row training cap (hers: 5M). Same data, same split dates, same 30-day label, and scored on **exactly the same test drives with the same evaluation code** as every v2 model, so this comparison is like-for-like. It is labelled **"teammate approach (re-implemented)"**. Her own published numbers are shown separately as quoted.""")
code("""P.step_teammate(cfg, an)   # trains once (~10-25 min), resumable stage by stage; skipped when done
print(json.dumps(json.load(open(cfg.p('teammate.json'))), indent=1))""")
code("""published = pl.DataFrame([
    dict(operating_point='primary threshold', precision='48.6% (95% CI 38.9-58.2%)', recall='8.7%', drives='54 of 621 failing caught, 57 false alarms'),
    dict(operating_point='broader', precision='39.7%', recall='20.3%', drives=''),
    dict(operating_point='broadest', precision='29.5%', recall='33.3%', drives='')])
print("Teammate's PUBLISHED results for run 29e33824 (quoted from the repo runbook, section 1.1; not re-run here):"); display(published)""")

md("""## 6. Evaluation — every model on the same test drives
Rules (same as the teammate's): per drive, test window 2026-05-11 → 05-31, 30-day horizon. A drive is "failing" if it fails within 30 days of any of its test days; its score is its highest daily score. **Every threshold is chosen on validation, then applied unchanged to test.**
* **At ~8.7% validation recall** (her primary operating point): test precision, recall, true/false alarms, lift (how many times likelier an alerted drive is to fail than a random one) and a 95% bootstrap range over drives.
* **drive_AP:** average precision over all thresholds (higher = better ranking overall).
* **False-alarm budget:** recall when allowed 5 false alarms per 10,000 healthy drives.
* **Policy saving:** cost avoided by the cost-based action policy — ⚠️ placeholder costs, not HPE's.""")
code("""baseline = dict(precision=0.486, recall=0.087, note='teammate run 29e33824, quoted from repo runbook, not re-run')
table, results = P.step_evaluate(cfg, baseline)
display(table.select('label', 'test_precision', 'prec_lo', 'prec_hi', 'test_recall', 'tp', 'fp', 'n_failing', 'lift', 'drive_AP', 'recall_at_5_per_10k', 'policy_saving_pct'))
print('survival metrics on test:', json.dumps(results['survival_metrics_test'], indent=1, default=float))""")
code("""# Plain-language comparison, computed from the table above (not written by hand)
t = {r['model']: r for r in table.to_dicts()}
def line(m):
    r = t[m]; return f"**{r['label']}**: precision {r['test_precision']:.1%} (95% range {r['prec_lo']:.1%}-{r['prec_hi']:.1%}) at recall {r['test_recall']:.1%}; drive AP {r['drive_AP']:.3f}; recall at 5 false alarms/10k {r['recall_at_5_per_10k']:.1%}"
v2 = [m for m in ('ens_aft_tcn', 'aft', 'tcn', 'hazard', 'cox', 'lgbm') if m in t]
best = max(v2, key=lambda m: t[m]['drive_AP'] or 0)
out = ['### Result', line('teammate') if 'teammate' in t else '- teammate re-implementation missing', line(best) + '  ← best v2 model by drive AP']
if 'teammate' in t:
    a, b = t[best], t['teammate']
    out.append(f"Drive AP: v2 {a['drive_AP']:.3f} vs teammate approach {b['drive_AP']:.3f} ({'higher' if a['drive_AP'] > b['drive_AP'] else 'not higher'}). "
               f"Precision ranges at the 8.7% operating point {'overlap, so that difference is not conclusive' if a['prec_lo'] <= b['prec_hi'] and b['prec_lo'] <= a['prec_hi'] else 'do not overlap'}.")
display(Markdown('\\n\\n'.join(out)))""")
md("## 7. Plots\n**PR curves:** precision vs recall per drive on test (up and to the right is better; the star is her published point). **Recall at budget:** how many failures each model catches for a fixed number of false alarms. **Policy saving:** share of (placeholder) failure cost avoided.")
code("""for f in ['pr_curves.png', 'recall_at_budget.png', 'policy_saving.png']: display(Image(os.path.join(cfg.out, f)))""")

md("""## 8. Self-healing agent (end-to-end)
Predictions alone do not heal anything. `src/hpe_v2/agent.py` decides, for every drive each day:
* **Inputs:** calibrated 30-day failure probability (AFT+TCN ensemble, calibrated on *validation*), predicted days-to-failure (AFT), and **data confidence** (share of the last 14 days the drive actually reported).
* **Actions:** warn → cordon (stop new writes) → migrate (copy data off) → drain (take out of service; only if failure is predicted within 7 days).
* **Guardrails:** low data confidence → at most a warning; at most 50 cordon/migrate/drain actions per day (highest risk first, the rest get a warning); migrate/drain need **human approval** (simulated as approved the next day); 7-day **cooldown** — no repeating the same action, but escalation is allowed; a migrated/drained drive is out of service.
* **Thresholds** come from the break-even points of the placeholder cost table (action cost ÷ failure cost it avoids). ⚠️ Costs are placeholders.

**Replay:** we walk through the test window day by day, feeding the agent only that day's scores, and count actions, failures pre-empted (an approved migrate/drain executed before the failure), false actions (cordon or stronger on a drive that did not fail within 30 days) and placeholder cost vs doing nothing.""")
code("""!cd /content && python -m pytest -q tests/test_agent.py""")
code("""rep = A.run_replay(cfg, approve_after_days=1)
display(pl.DataFrame([{k: v for k, v in rep['summary'].items() if not isinstance(v, dict)}]))
print('actions:', rep['summary']['actions']); print('placeholder cost:', rep['summary']['placeholder_cost'])
pd_ = rep['per_day']
fig, ax = plt.subplots(figsize=(7, 3)); ax.bar([str(d)[5:] for d in pd_['day']], pd_['n'], label='all actions'); ax.bar([str(d)[5:] for d in pd_['day']], pd_['drastic'], label='migrate/drain'); ax.legend(); plt.xticks(rotation=60); ax.set_title('Agent actions per day (test window replay)'); display(fig); plt.close(fig)""")
code("""# Sensitivity: what if humans never approve drastic actions, or the daily cap is tighter?
rows = []
for name, pol, appr in [('approve next day, cap 50', A.Policy(), 1), ('never approved', A.Policy(), None), ('approve next day, cap 10', A.Policy(max_actions_per_day=10), 1)]:
    s = A.run_replay(cfg, pol, appr)['summary']
    rows.append(dict(scenario=name, failing=s['failing_drives'], preempted=s['failures_preempted'], false_actions=s['false_actions_cordon_or_stronger'],
                     cost_total=s['placeholder_cost']['total'], cost_do_nothing=s['placeholder_cost']['do_nothing']))
A.run_replay(cfg, A.Policy(), 1)  # leave the default run's files in outputs
display(pl.DataFrame(rows))""")
md("""## 9. Summary and limits
* All numbers above are produced by this run from saved predictions; the teammate's published figures are quoted and kept separate from the re-implementation.
* The teammate comparison is a **re-implementation** of her method on our features — the closest fair comparison possible without her frozen run's artifacts.
* Costs in the policy and the agent are **placeholders**; real HPE costs would change the thresholds, not the method.
* Q3 2026 stays sealed for a final, untouched check.
* Outputs saved to `MyDrive/HPE_v2/hpe_v2_outputs` (`results_table.csv`, `results.json`, plots, `agent_replay.json`, `agent_per_day.csv`, `agent_actions.csv`). After running, **File → Save** keeps the outputs inside this notebook on Drive.""")
nbf.validate(nb); nbf.write(nb, "HPE_v2_end_to_end.ipynb"); print(len(C), "cells")
