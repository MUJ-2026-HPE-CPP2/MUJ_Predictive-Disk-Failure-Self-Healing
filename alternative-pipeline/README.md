# Alternative pipeline: survival-model approach (Aryan Rastogi)

An alternative to the repo's two-stage LightGBM pipeline for disk failure prediction, trained on Backblaze Q1+Q2 2026 data with the same splits (train rows up to 2026-03-16, 30-day purge, validation 2026-04-16 to 05-10, test 2026-05-11 to 05-31).

## Architecture

- **XGBoost AFT** and **Cox** survival models
- **TCN** (temporal convolutional network) over each drive's last 30 days of SMART readings
- Per-family **isolation-forest** anomaly score
- Rule-based **self-healing agent** replayed day by day over the test window

## Leak-free training

Survival targets are right-censored at 2026-04-15 for training rows and 2026-06-09 for validation rows, matching `survival_bounds` in the main pipeline. Ensemble ranks use validation scores as the reference, the test false-alarm budget uses only the drive count, drive families come from training-period drives, and the anomaly model and TCN are fitted on the capped training sample. `tests/test_targets.py` and `tests/test_clean.py` check these rules.

## Notebook

- `notebooks/HPE_v2_clean.ipynb`: the clean run on Colab (L4), with saved outputs: leak checks and the full model comparison. Built by `build_clean.py`; it runs `src/run_clean.py`.

The comparison step also re-scores earlier runs' saved predictions from Google Drive, so it expects those outputs to exist there.

## Data and models

Datasets, checkpoints and output files are stored on Google Drive and are not committed.

## Structure

- `src/hpe_v2/`: pipeline modules
- `src/run_clean.py`: headless runner
- `tests/`: test suite (`PYTHONPATH=src pytest tests`)
- `docs/`: architecture diagram
