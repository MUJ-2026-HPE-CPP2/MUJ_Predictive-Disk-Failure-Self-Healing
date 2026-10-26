"""Tiny fake Backblaze-format CSVs, only for testing the code path locally."""
import datetime as dt, os, sys
import numpy as np, polars as pl
out = sys.argv[1]; os.makedirs(out, exist_ok=True)
rng = np.random.default_rng(0); N = 3000
models = rng.choice(["ST12000NM0008", "HGST HUH721212ALN604", "TOSHIBA MG07ACA14TA", "CT250MX500SSD1"], N)
serial = [f"S{i:06d}" for i in range(N)]
fail_day = np.where(rng.random(N) < 0.08, rng.integers(10, 182, N), 10**6)
leave = np.where(rng.random(N) < 0.03, rng.integers(30, 182, N), 10**6)
s5 = np.zeros(N); hours = rng.integers(1000, 50000, N).astype(float)
for d in range(182):
    day = dt.date(2026, 1, 1) + dt.timedelta(days=d)
    alive = (fail_day >= d) & (leave > d) & (rng.random(N) > 0.01)
    near = (fail_day - d < 25) & (rng.random(N) < 0.5)
    s5 += near * rng.integers(0, 5, N); hours += 24
    cols = {"date": [day.isoformat()] * N, "serial_number": serial, "model": models,
            "capacity_bytes": [12000138625024] * N, "failure": (fail_day == d).astype(int)}
    for i in [1, 5, 7, 9, 187, 188, 193, 194, 196, 197, 198, 199, 241, 242]:
        raw = {5: s5, 9: hours, 194: rng.integers(20, 45, N), 197: s5 * 0.3}.get(i, rng.poisson(0.05, N) * (1 + near * 3))
        cols[f"smart_{i}_raw"] = np.round(raw)
        cols[f"smart_{i}_normalized"] = np.full(N, 100)
    if d % 50 == 0:
        cols.pop("smart_241_raw")  # mimic missing columns on some days
    pl.DataFrame(cols).filter(pl.Series(alive)).write_csv(f"{out}/{day.isoformat()}.csv")
