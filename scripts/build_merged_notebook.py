"""Writes notebooks/HPE_merged.ipynb, the Colab (High-RAM) runner for the
merged approach. Re-run after editing: `uv run python scripts/build_merged_notebook.py`."""

# ruff: noqa: E501  (long lines are notebook cell source)
from __future__ import annotations

import json
import subprocess
from pathlib import Path

OUT = Path("notebooks/HPE_merged.ipynb")


def _lines(text: str) -> list[str]:
    return text.strip().splitlines(keepends=True)


def md(text: str) -> dict:
    return {"cell_type": "markdown", "metadata": {}, "source": _lines(text)}


def code(text: str) -> dict:
    return {
        "cell_type": "code",
        "execution_count": None,
        "metadata": {},
        "outputs": [],
        "source": _lines(text),
    }


cells = [
    md(
        """
# HPE drive-failure prediction - merged approach (Colab, High-RAM)

Runs this repository's pipeline end to end on real Backblaze data
(Q4 2025 + Q1 2026 + Q2 2026), then the merged-approach stages:

| Stage | Command |
|---|---|
| LightGBM (+ two-stage re-ranker) | `make train TRAIN_ARGS="--keep-work-dir --save-scores"` |
| LSTM | `make train-sequence` |
| TCN (from aryan_v2) | `make train-sequence SEQUENCE_ARGS="--arch tcn"` |
| XGBoost AFT + Cox (from aryan_v2), rank-blend ensembles, side-by-side evaluation | `make train-merged` |
| MAPE-K agent on the ensemble score | `make agent-fleet ARGS="--scores-path ..."` |

Splits are `configs/model.yaml`'s: train rows to 2026-01-15 (30-day purge before
train_end 2026-02-14), validation 2026-02-15..2026-03-31, test 2026-04-01..2026-05-31;
June 2026 only completes the test labels. Q3 2026 is not downloaded.
Survival targets use outcomes only up to train_end; `train_merged_models` asserts it.

**Runtime:** Runtime -> Change runtime type -> High-RAM (CPU is enough).
Each step prints its wall time and the peak memory of its process, and the
results are displayed inline, so a saved copy of this notebook keeps them.
"""
    ),
    md(
        """
## 1. Repository

No token is stored here. Use ONE of:

* **Upload** a zip of the repo (branch `merged-approach`) to `/content` and set `REPO_ZIP`.
* **Google Drive:** mount Drive and set `REPO_DIR` to the checkout on Drive (it is copied
  to local disk, which is much faster for the data steps).
* **Clone with your own auth** in a terminal cell (e.g. `gh auth login`, then
  `gh repo clone <owner>/<repo> /content/repo -- -b merged-approach`).
"""
    ),
    code(
        """
import os
import pathlib
import shutil
import subprocess
import zipfile

REPO_ZIP = ""                        # e.g. "/content/repo.zip"
REPO_DIR = "/content/repo"           # or a Drive path such as "/content/drive/MyDrive/repo"
MOUNT_DRIVE = False

if MOUNT_DRIVE:
    from google.colab import drive
    drive.mount("/content/drive")

WORK = pathlib.Path("/content/repo_local")
if REPO_ZIP:
    shutil.rmtree(WORK, ignore_errors=True)
    with zipfile.ZipFile(REPO_ZIP) as zf:
        zf.extractall("/content/_repo_unzip")
    unzipped = pathlib.Path("/content/_repo_unzip")
    tops = [p for p in unzipped.iterdir() if p.is_dir()]
    nested = len(tops) == 1 and not (unzipped / "Makefile").exists()
    src = tops[0] if nested else unzipped
    shutil.move(str(src), WORK)
elif pathlib.Path(REPO_DIR).resolve() != WORK.resolve():
    shutil.rmtree(WORK, ignore_errors=True)
    shutil.copytree(REPO_DIR, WORK, ignore=shutil.ignore_patterns(".venv", "data", "mlruns"))
assert (WORK / "pipelines" / "train_merged_models.py").exists(), "not the merged-approach branch"
os.chdir(WORK)
print(subprocess.run("git log -1 --format='%H %s' 2>/dev/null || echo '(no git metadata)'",
                     shell=True, capture_output=True, text=True).stdout)
"""
    ),
    md("## 2. Environment (uv, CPU torch)"),
    code(
        """
!pip -q install uv
!uv sync --extra torch 2>&1 | tail -3
!uv pip list 2>/dev/null | grep -Ei "^(lightgbm|xgboost|torch|polars) "
"""
    ),
    md(
        """
## 3. Memory-safe settings

The pipeline caps its own resident memory (`resource_limits.max_memory_gb`,
default 20 GB). Here the cap is set to 75% of this machine's RAM, scratch goes
to local disk, and the sequence models use every CPU.
"""
    ),
    code(
        """
import psutil
import yaml

total_gb = psutil.virtual_memory().total / 1e9
cap_gb = int(total_gb * 0.75)
cfg_path = pathlib.Path("configs/data.yaml")
cfg = yaml.safe_load(cfg_path.read_text())
cfg["resource_limits"]["max_memory_gb"] = cap_gb
cfg["resource_limits"]["scratch_dir"] = "/content/scratch"
cfg_path.write_text(yaml.safe_dump(cfg, sort_keys=False))
pathlib.Path("/content/scratch").mkdir(exist_ok=True)
THREADS = os.cpu_count()
print(f"RAM {total_gb:.1f} GB -> cap {cap_gb} GB; CPUs {THREADS}; disk free",
      shutil.disk_usage("/content").free // 10**9, "GB")
if total_gb < 40:
    print("WARNING: this is not a High-RAM runtime; the full run may hit the memory cap.")
"""
    ),
    code(
        """
import resource
import time

LOG = []

def step(name, cmd):
    \"\"\"Runs one pipeline step, streaming its output; records wall time and the peak RSS
    of the largest child process. Stops the notebook on failure.\"\"\"
    print(f"\\n=== {name}: {cmd}", flush=True)
    t = time.time()
    before = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    proc = subprocess.Popen(
        cmd, shell=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
    )
    tail = []
    for line in proc.stdout:
        tail.append(line)
        tail = tail[-400:]
        print(line, end="", flush=True)
    rc = proc.wait()
    peak = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    LOG.append({"step": name, "seconds": round(time.time() - t, 1), "exit_code": rc,
                "peak_rss_gb_so_far": round(peak / 1e6, 2), "peak_grew": peak > before})
    last = LOG[-1]
    print(f"=== {name}: exit {rc}, {last['seconds']} s, "
          f"largest child RSS so far {last['peak_rss_gb_so_far']} GB")
    if rc != 0:
        raise RuntimeError(f"{name} failed with exit code {rc}; see the output above")
"""
    ),
    md(
        """
## 4. Data: Backblaze Q4 2025, Q1 2026, Q2 2026

About 12 GB of zips per two quarters; each archive is deleted once its CSVs
are extracted, to keep disk free.
"""
    ),
    code(
        """
for q in ["Q4_2025", "Q1_2026", "Q2_2026"]:
    step(f"download {q}", f"uv run python pipelines/download_backblaze.py --quarters {q}")
    for z in pathlib.Path("data/raw/backblaze/_archives").glob(f"data_{q}.zip"):
        z.unlink()
print(len(list(pathlib.Path("data/raw/backblaze").glob("*.csv"))), "daily CSVs")
"""
    ),
    md("## 5. This pipeline: bronze -> silver -> gold features and labels"),
    code(
        """
step("ingest", "make ingest-backblaze")
step("silver", "make build-silver")
step("features", "make build-features")
step("labels", "make build-labels")
"""
    ),
    md("## 6. Models"),
    code(
        """
step("lightgbm", 'make train TRAIN_ARGS="--keep-work-dir --save-scores"')
step("lstm", f'make train-sequence SEQUENCE_ARGS="--threads {THREADS}"')
step("tcn", f'make train-sequence SEQUENCE_ARGS="--arch tcn --threads {THREADS}"')
step("merged", "make train-merged")
"""
    ),
    md("## 7. Results (validation-tuned thresholds, applied to test; per drive)"),
    code(
        """
import json

import pandas as pd

REPORTS = pathlib.Path("data/audit/data_quality_reports")
rep = json.loads((REPORTS / "merged_evaluation_report.json").read_text())
print("split windows:", rep["split_windows"])
print("rows compared:", {s: rep["coverage"][s]["common_rows"] for s in ("validation", "test")})
display(pd.DataFrame(rep["labels"]).T)
rows = []
for name, m in rep["models"].items():
    t = m["test_drive_level"]
    rows.append({
        "model": name,
        "val_threshold": m["threshold"]["threshold"],
        "val_target_met": m["threshold"]["target_met"],
        "test_drive_precision": t["precision"],
        "test_drive_recall": t["recall"],
        "test_caught": t["caught_drive_count"],
        "test_false_alarms": t["false_alarm_drive_count"],
        "test_failing_drives": t["failing_drive_count"],
        "test_row_auroc": m["test_row_auroc"],
        "test_row_auprc": m["test_row_auprc"],
    })
display(pd.DataFrame(rows).set_index("model"))
print("bootstrap CIs (test, per drive):")
cis = {n: m["test_drive_ci"] for n, m in rep["models"].items()}
print(json.dumps(cis, indent=1, default=str)[:4000])
par = []
for name, m in rep["models"].items():
    for r in m["precision_at_recall"]:
        test = r.get("test") or {}
        par.append({"model": name, "target_recall": r["target_recall"], "threshold": r["threshold"],
                    "test_precision": test.get("precision"), "test_recall": test.get("recall")})
display(pd.DataFrame(par))
"""
    ),
    md("## 8. MAPE-K agent on the ensemble score (test window)"),
    code(
        """
scores = "/content/scratch/merged/merged_scores_h30.parquet"
step("agent", f'make agent-fleet ARGS="--scores-path {scores} --start-date 2026-04-01 '
              f'--end-date 2026-05-31 --score --out data/audit/agent_fleet_merged.json"')
agent = json.loads(pathlib.Path("data/audit/agent_fleet_merged.json").read_text())
summary = {k: v for k, v in agent.items() if not isinstance(v, list)}
print(json.dumps(summary, indent=2, default=str)[:6000])
"""
    ),
    md("## 9. Step log and saved outputs"),
    code(
        """
display(pd.DataFrame(LOG))
out = pathlib.Path("/content/outputs")
out.mkdir(exist_ok=True)
for p in ["data/audit/data_quality_reports/merged_evaluation_report.json",
          "data/audit/data_quality_reports/sequence_evaluation_report.json",
          "data/audit/data_quality_reports/sequence_evaluation_report_tcn.json",
          "data/audit/agent_fleet_merged.json",
          "/content/scratch/merged/agent_thresholds_h30.json"]:
    if pathlib.Path(p).exists():
        shutil.copy(p, out)
pd.DataFrame(LOG).to_csv(out / "step_log.csv", index=False)
shutil.make_archive("/content/merged_outputs", "zip", out)
print("saved /content/merged_outputs.zip:", sorted(x.name for x in out.iterdir()))
"""
    ),
]

nb = {
    "nbformat": 4,
    "nbformat_minor": 5,
    "metadata": {
        "kernelspec": {"name": "python3", "display_name": "Python 3"},
        "language_info": {"name": "python"},
        "colab": {"provenance": []},
    },
    "cells": [{"id": f"cell-{i:02d}", **c} for i, c in enumerate(cells)],
}
OUT.parent.mkdir(exist_ok=True)
OUT.write_text(json.dumps(nb, indent=1) + "\n")
# The repo lints notebooks; format the cells so `make lint` stays clean.
subprocess.run(["ruff", "format", "--quiet", str(OUT)], check=True)
print(f"wrote {OUT} ({len(cells)} cells)")
