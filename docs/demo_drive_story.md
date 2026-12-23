# The Single-Drive 90-Day MAPE-K Story Demo

A standalone, single-screen Streamlit application (`make demo-drive-app`) optimized for
WQHD (2560×1440) full-screen browsers. It plays back an individual hard disk's 92-day
journey through Q3 2026 (`2026-07-01` to `2026-09-30`), showing how the predictive model
scores daily SMART telemetry, how the MAPE-K loop and guardrail engine evaluate the drive,
how data is evacuated across a 5-drive replication group, and how the agent's decision
compares against the drive's real failure outcome.

Unlike the fleet-wide Q3 replay (`docs/demo_q3_replay.md`), which renders 355k+ drives on a
datacenter map, this view zooms in on **one selected drive at a time** in a compact
single-screen layout designed to fit without vertical scrolling.

---

## 1. Running it locally

```bash
make demo-drive-story   # builds the ~28 KB standalone bundle in data/demo/q3_drive_story/
make demo-drive-app     # launches the Streamlit app on http://localhost:8501
```

| Target / Script | Purpose | Output |
|---|---|---|
| `make demo-drive-story` | Runs `pipelines/build_drive_story.py` to extract curated drives from `data/demo/q3_replay/` (and optional extra SMART columns from `data/tmp/demo_q3/daily_scores/`) | `data/demo/q3_drive_story/` (`meta.json`, `drives.parquet`, `timeseries.parquet`, `events.parquet`) |
| `make demo-drive-app` | Runs `uv run streamlit run src/dashboards/drive_story/app.py` | Interactive single-screen UI |
| `make demo-drive-package` | Runs `scripts/package_drive_demo.sh` to export a portable archive | `dist/q3-drive-story-demo-<sha>.tgz` (~700 KB) |

---

## 2. Curated Drives (`warn`, `cordon`, `migrate`, `drain`)

`pipelines/build_drive_story.py` selects six drives from the pre-generated Q3 replay
spotlights (`data/demo/q3_replay/meta.json`) so every action tier and guardrail path can be
demonstrated:

| Tier Badge | Drive ID | What It Demonstrates |
|---|---|---|
| `WARN` | `2AGME2VY` | Crossed the `warn` threshold on Jul 01 and stayed on watch without escalating before failing on Sep 19 (`warned_failure`) |
| `CORDON` | `ZLW18ESX` | Cordoned on Jul 02 (new writes blocked); failed safely 30 days later on Aug 01 (`prevented`) |
| `MIGRATE` | `VKH9THBX` | Data migrated off ahead of failure on Aug 01 (`prevented`) |
| `MIGRATE · 30D LEAD` | `98N0B00WV97G` | Longest early warning: migrated on Jul 02, a full 30 days before failing on Aug 01 (`prevented`) |
| `DRAIN` | `44G0B019V4MJ` | Crossed the highest-confidence `drain` cutoff on Aug 09 and was drained 27 days before failing on Sep 05 (`prevented`) |
| `DRAIN · GUARDRAIL` | `ZHZ3EXFH` | Agent proposed a `drain` on Jul 01; `HARD_MAX_DRAINS` stopped it for human review, and an operator approved it on Jul 02 |

---

## 3. Single-Screen Layout & Controls

Every widget is arranged to fit on one screen without scrolling:

1. **Top Bar & Controls Row**:
   - **Hard Disk**: Switch between the curated `WARN`, `CORDON`, `MIGRATE`, and `DRAIN` drives.
   - **Window (`Time Scale`)**: View `Full 90 Days`, `Up to Current Day`, or `±14d Around Decision`.
   - **Playback (`▶ Play / ⏸ Pause`, `◀`, `▶`, `⏭ Decision`, `Day` slider)**: Step day by day or auto-play at `1×`, `2×`, or `4×` speed using `@st.fragment` (no full-page reload).
2. **Day-Basis Progress Bar**:
   - Shows `Day X of 92 · YYYY-MM-DD`, percentage of the Q3 window elapsed, and purple milestone dots marking every decision/failure date.
3. **Hero Row (4 Columns)**:
   - **Drive Info**: Serial, drive model, datacenter/vault/pod location, capacity, power-on hours, live agent state pill, and warning lead time.
   - **Live Evaluation Gauges**: Three circular SVG donut gauges for **Failure Risk (`p_fail`)**, **Guardrails (11 Rules)**, and **Reliability Trust Score**.
   - **Pod Simulation · 5-Drive Replication Group**: An isometric 5-drive array representing a software-defined distributed replication/erasure-coding group (not hardware RAID): **1 target drive** in the center flanked by **4 healthy peer drives**. The center drive glows by live state (`warned`, `review`, `cordon`, `migrate`/`drain` with dashed transfer arcs and evacuation progress bar, `prevented`, or `warned_failure`) to show data moving off the failing drive before failure lands.
   - **Agent Decision vs. Failure Outcome**: Summarizes how the agent's action relates to the drive's failure (e.g., `PREVENTED via DRAIN (27d early)` or `GUARDRAIL STOP — HARD_MAX_DRAINS`) alongside the latest audit events.
4. **MAPE-K Agent & Reliability Pipeline**:
   - Six color-coded stage cards (`1. Monitor` → `2. Analyze` → `3. Plan` → `4. Guardrails` → `5. Execute` → `6. Validate & Trust`) updating dynamically for the selected day.
5. **3-Column Glowing Area Charts**:
   - **Failure Risk (`p_fail`) vs. Tiers** (with dashed `warn`, `cordon`, `migrate`, `drain` cutoffs), **Reallocated Sectors (SMART 5)**, and **Pending Sectors (SMART 197)** / **Reported Uncorrectable (SMART 187)**, all synced to the current-day cursor.

---

## 4. Exporting and Running on Another Computer

To package the standalone app and data into a portable `.tgz` archive:

```bash
make demo-drive-story     # ensure data/demo/q3_drive_story/ is built
make demo-drive-package   # writes dist/q3-drive-story-demo-<sha>.tgz
```

On the target Linux or macOS machine (requires [uv](https://docs.astral.sh/uv/) and internet
access on the first run to fetch Python packages from `uv.lock`):

```bash
tar xzf q3-drive-story-demo-*.tgz
cd q3-drive-story-demo-*
./run_demo.sh
```

See `scripts/drive_demo_package/INSTALL.md` for port and network flags (`--server.port`,
`--server.address 0.0.0.0`).

---

## 5. Code & Tests

| File | Role |
|---|---|
| `pipelines/build_drive_story.py` | Extracts the standalone curated bundle into `data/demo/q3_drive_story/` |
| `src/dashboards/drive_story/story_data.py` | Pure, Streamlit-free view-model helpers (state reconstruction, gauges, MAPE-K trace) |
| `src/dashboards/drive_story/app.py` | Single-screen Streamlit UI |
| `tests/unit/test_drive_story.py` | Unit tests covering tier coverage, day-by-day state transitions, and guardrail human-review traces |

Run checks with:

```bash
uv run ruff check pipelines/build_drive_story.py src/dashboards/drive_story tests/unit/test_drive_story.py
uv run mypy src/dashboards/drive_story pipelines/build_drive_story.py
uv run pytest tests/unit/test_drive_story.py
```
