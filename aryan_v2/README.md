# Aryan's V2 Disk Failure Prediction Pipeline

This is Aryan Rastogi's v2 survival-model approach for disk failure prediction, trained on Backblaze Q1+Q2 2026 data.

## Architecture

The pipeline combines:
- **XGBoost AFT** (Accelerated Failure Time) and **Cox Proportional Hazards** models for survival analysis
- **TCN** (Temporal Convolutional Network) for time-series feature extraction
- **Rule-based self-healing agent** for automated remediation

## Notebooks

- **HPE_v2_end_to_end.ipynb** — Complete pipeline walkthrough with results
- **HPE_v2_improvements.ipynb** — Iterative model improvements and ablation studies
- **HPE_v2_round2.ipynb** — Second round of experiments and refinements

All notebooks contain saved outputs from training runs.

## Data and Models

Model checkpoints and datasets are stored on Google Drive and are not committed to this repository.

## Structure

- `src/hpe_v2/` — Core pipeline modules (ingest, features, models, agent, evaluation)
- `tests/` — Test suite
- `build_*.py` — Build scripts for notebooks and presentations
- `docs/` — Architecture diagrams and documentation
- `notebooks/` — Jupyter notebooks with full experiment results
