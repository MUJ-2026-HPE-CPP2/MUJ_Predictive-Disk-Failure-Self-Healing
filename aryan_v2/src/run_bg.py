"""Headless runner: python run_bg.py evaluate tcn evaluate  (survives tab reloads; Drive must be mounted)."""
import sys, os, json, shutil, time, traceback, glob
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hpe_v2.config import Cfg
from hpe_v2 import pipeline as P

ROOT = os.environ.get("HPE_ROOT", "/content/drive/MyDrive/HPE_v2")
LOCAL = os.environ.get("HPE_LOCAL", "/content")
CSV_DIR = os.environ.get("HPE_CSV_DIR")            # test only: synthetic CSVs
SMOKE = os.environ.get("HPE_SMOKE", "0") == "1"    # test only
BASELINE = dict(precision=0.486, recall=0.087, note="v1 two-stage LightGBM run 29e33824, quoted from repo runbook, not re-run")
STATUS = os.path.join(ROOT, "run_status.json")

def now(): return time.strftime("%Y-%m-%d %H:%M:%S")
def log(*a): print(f"[{now()}]", *a, flush=True)
def status(step, state, **kw):
    d = dict(step=step, state=state, time=now(), **kw)
    with open(STATUS + ".tmp", "w") as fh: json.dump(d, fh)
    os.replace(STATUS + ".tmp", STATUS)

def main(steps):
    os.makedirs(ROOT, exist_ok=True)
    if os.path.exists(os.path.join(ROOT, "DONE")): os.remove(os.path.join(ROOT, "DONE"))
    cfg = Cfg(smoke=SMOKE, root=ROOT, local_root=LOCAL)
    cfg.tcn_epochs = None if SMOKE else 4
    if SMOKE: cfg.smoke_keep_per_mille = 1000
    log("steps:", steps, "| work:", cfg.work)
    drives, an = None, cfg.p("anomaly_{split}.parquet")
    for i, s in enumerate(steps):
        status(s, "running", index=i, steps=steps); log(f"start {s} ({i + 1}/{len(steps)})")
        t0 = time.time()
        try:
            if s in ("ingest", "features", "tcn") and drives is None:
                drives = P.step_ingest(cfg, csv_dir=CSV_DIR)
            if s == "features": an = P.step_features(cfg, drives)
            elif s in ("lgbm", "hazard", "aft", "cox"): P.step_model(cfg, an, s)
            elif s == "tcn": P.step_tcn(cfg, drives)
            elif s == "teammate": P.step_teammate(cfg, an)
            elif s == "agent":
                from hpe_v2 import agent; print(agent.run_replay(cfg)["summary"], flush=True)
            elif s == "evaluate":
                table, _ = P.step_evaluate(cfg, BASELINE); print(table, flush=True)
            elif s != "ingest": raise ValueError(f"unknown step {s}")
        except Exception as e:
            traceback.print_exc(); status(s, "failed", error=repr(e)); log("FAILED", s); sys.exit(1)
        status(s, "done", index=i, steps=steps); log(f"done {s} in {time.time() - t0:.0f}s")
    dst = os.path.join(ROOT, "outputs"); os.makedirs(dst, exist_ok=True)
    for f in ["results_table.csv", "results.json"] + [os.path.basename(x) for x in glob.glob(os.path.join(cfg.out, "*.png"))]:
        if os.path.exists(os.path.join(cfg.out, f)): shutil.copy2(os.path.join(cfg.out, f), dst)
    status("all", "DONE", steps=steps)
    with open(os.path.join(ROOT, "DONE"), "w") as fh: fh.write(now() + "\n")
    log("ALL DONE; outputs copied to", dst)

if __name__ == "__main__":
    main(sys.argv[1:] or ["evaluate", "tcn", "evaluate"])
