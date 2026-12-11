# The web frontend for the replay demo

A presentation front end for the recorded Q3 replay (`docs/demo_q3_replay.md`): the same
recording the Streamlit app plays, shown as a React app with a fleet view, an animated
pipeline and a results panel. It runs on the **same engine and the same data**, so every
number matches the Streamlit app for the same recording and cost assumptions.

| Part | Where | What it does |
|---|---|---|
| Backend | `src/dashboards/web_api/` (`service.py`, `app.py`) | A small read-only FastAPI app over one recorded replay folder. It also serves the built frontend. |
| Frontend | `web/` (React, Vite, TypeScript) | Built once to `web/dist/` and served by the backend, so the demo runs with one command. |
| Tests | `tests/unit/test_web_api.py` | The API's figures against the engine's functions, on the tiny test recording. |

## Running it

```bash
make web-demo                                   # data/demo/q3_replay on http://127.0.0.1:8600
make web-demo BUNDLE=path/to/q3_replay PORT=8610
make web-demo BUNDLE=... SCORES=data/tmp/demo_q3/daily_scores   # optional, see below
```

The first run builds the frontend (`make web-build`: `npm ci && npm run build` in `web/`,
which needs Node 18 or newer). After that, only Python is needed. Without `make`:

```bash
(cd web && npm ci && npm run build)
uv run python -m src.dashboards.web_api.app --bundle data/demo/q3_replay --port 8600
```

`--bundle` defaults to `$DEMO_BUNDLE_DIR`, then `data/demo/q3_replay`, and `--scores` defaults
to `$DEMO_SCORES_DIR`: the same variables the Streamlit app reads.

### Pointing it at the real recording

The recording is the folder `make demo-q3-replay` writes (`data/demo/q3_replay/`). On a computer
without the Backblaze data, use the packaged copy:

```bash
tar xzf q3-replay-demo-<sha>.tgz                # from `make demo-q3-package`, about 7 MB
make web-demo BUNDLE=q3-replay-demo-<sha>/data/demo/q3_replay
```

Nothing else changes. The app detects the unit-test recording (scorer `test_scorer`, or fewer
than 100 drives) and then shows a **SAMPLE DATA** badge and says so in the footer. With the
real recording, the badge is gone.

`SCORES` is optional. With the daily score cache (`make demo-q3-scores`), hovering or opening
any drive also shows that day's SMART counters. Without it, only the featured (spotlight)
drives carry counters, because the packaged recording keeps them for those drives alone.

## What is on screen

- **Fleet.** Every drive as one cell, grouped by datacenter, then vault (20 storage pods), then
  pod (60 drive slots): Backblaze's own layout, from the recording's `drives.parquet`. Colours
  are the engine's display states (`states.npy`): healthy, on watch, needs approval, protected
  (cordoned, migrated or drained), prevented, failed after a warning, unplanned, failed after a
  false alarm, false alarm. A drive the agent has not touched but that scores at or above the
  watch line glows amber by risk level (the same rule as the Streamlit map). Today's events
  pulse. Click a datacenter to zoom in. Hover a drive for its model, place, risk score, level,
  state and today's events. Click it to open it and trace it through the pipeline.
- **Playback.** Play or pause, day by day, story moment by moment (the recording's tour), speed
  (1×, 2×, 4× or 8× days a second) and a date scrubber with the story moments marked. The space
  bar plays or pauses, and the arrow keys step. The URL keeps the view, day, drive and baseline,
  so a link opens the same screen.
- **Pipeline.** SMART telemetry → features → frozen model → decision → guardrails → action →
  outcome, with each stage's count for the day. Click a stage for details: the 10 SMART
  attributes (`configs/features.yaml`), the model card (`model.json`), the cut-offs, the
  guardrail rules (`configs/guardrails.yaml`) and the stops so far, the action ladder, and the
  failure mix. With a drive selected, every stage shows that drive's path on that day. Each
  panel names its source.
- **Results.** Failures prevented, unplanned failures, false alarms, average warning, net
  savings and human approvals; the failure-mix donut; cumulative cost against replacing on
  failure; net savings over time; the savings worked through; and the cost assumptions, which
  you can change with sliders.
- **Replace on failure (toggle).** The same fleet and the same real failures with no
  prediction: every failure is unplanned at full cost. This is the engine's own reactive
  baseline (`cost_timeline`'s `reactive` column). A simple-rule baseline, such as "act when
  SMART 5 rises", is not in the recording, so it is not offered.

## Where the numbers come from

The backend loads the recording with the Streamlit app's own `components.load_bundle` and
computes nothing new:

| Figure | From |
|---|---|
| Per-day KPIs (prevented, unplanned, false alarms, warning, approvals) | `days.parquet`, the engine's recorded rows; unplanned = `components.unplanned_failures` |
| Net savings, cost curves, reactive cost | `components.costs_of` → `src/simulator/replay.py` `cost_timeline` |
| Savings breakdown | `components.savings_breakdown` |
| Failure mix | `components.failure_mix` |
| Decision feed text | `components.feed_items`; event rings `components.highlight_events` |
| Agent hit rate | `components.agent_hit_rate` |
| Drive states and risk | `states.npy`, `risk.parquet` |
| Model card | `model.json`; a recording without one gets the frozen scorer described from the repo by `src/simulator/scorer_card.py` `describe_scorer` (no top features, because their names need the gold table) |

`tests/unit/test_web_api.py` checks that the API's savings equal `cost_timeline`,
`savings_breakdown` and the recording's own `meta.json` summary, with the default costs and
with changed ones.

What the frontend works out for itself is presentation only: the grid layout, the colour
blend for at-risk drives, and the story caption (the same rule as
`components.story_slot_html`: the moment stepped to, else the latest within 4 days, else the
next one).

## What it does not do

- **It is read-only.** No writes to the recording, the score cache or `data/audit/`. It never
  scores data, so it adds no line to `data/audit/test_access_log.jsonl`. The tests fail if it
  tries to.
- **No live agent.** The Streamlit "Live agent" page steps the engine with a person approving
  actions. That needs the daily score cache and the gold features, so it stays in Streamlit.
- **Risk below the watch line.** The recording keeps scores only at or above the watch line
  (`risk.parquet`). Below it, a drive's exact score is shown only when the score cache is
  available.

## Developing

```bash
make web-demo BUNDLE=...                         # backend on :8600
cd web && npm run dev                            # Vite on :5173, /api proxied to :8600 (WEB_API=...)
uv run pytest tests/unit/test_web_api.py
```
