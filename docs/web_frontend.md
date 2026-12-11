# The web frontend for the replay demo: a workflow canvas

The recorded Q3 replay (`docs/demo_q3_replay.md`), shown as an automation workflow in the style
of n8n: the daily SMART telemetry flows through the feature builder, the failure model and the
risk filter into the agent's loop, and out to an outcome ledger. Press **Execute workflow** and
each replayed day runs through the canvas: data moves along the edges with item counts, nodes
light up as they run, and the agent loop takes one at-risk drive per cycle (observe → analyze →
plan → guardrails → execute or human approval → verify → back to observe). It runs on the **same
engine and the same recording** as the Streamlit app, so every number matches.

| Part | Where | What it does |
|---|---|---|
| Backend | `src/dashboards/web_api/` (`service.py`, `flow.py`, `app.py`) | A small read-only FastAPI app over one recorded replay folder. `flow.py` turns one recorded day into what each node received and emitted. It also serves the built frontend. |
| Frontend | `web/` (React, Vite, TypeScript, React Flow) | Built once to `web/dist/` and served by the backend, so the demo runs with one command. |
| Tests | `tests/unit/test_web_api.py` | The API's figures against the engine's own, on the tiny test recording. |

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
than 100 drives) and then shows a **SAMPLE DATA** badge in the top bar. With the real
recording, the badge is gone.

`SCORES` is optional. With the daily score cache (`make demo-q3-scores`), the telemetry node
shows each drive's SMART counters and the model node shows every drive's score, including those
below the watch line. Without it, those nodes say so and show what the recording has: the
counts, and the scores at or above the watch line.

## What is on screen

- **The canvas.** Left to right: *Daily SMART telemetry* (the trigger, one run per day) →
  *Feature builder* (10 SMART counters → 246 features, `configs/features.yaml`) → *Failure
  model* (the recording's scorer) → *Risk filter*, an IF node: healthy drives go to *No action*,
  drives at or above the watch line go to the *Agent loop*. The loop is a sub-workflow drawn as
  a ring, named after `src/agent/graph.py`: *Observe* (monitor) → *Analyze* → *Plan action*
  (score → watch, cordon, migrate or drain) → *Guardrails*, an IF node (allowed → *Execute
  action*; blocked → *Human approval*) → *Verify outcome* (validate) → back to *Observe* for the
  next drive. *Verify outcome* feeds the *Outcome ledger* (prevented, unplanned, false alarms,
  net savings). A second edge from the telemetry carries the real failures that land that day
  straight to the ledger. Pan, zoom, minimap and zoom controls work as in any React Flow canvas.
- **Running it.** *Execute workflow* runs the day on the scrubber. *Play* runs every day from
  there to the end; *Step* advances one step; speed is 0.5× to 4×. When guardrails send a drive
  to a person, playback stops on *Human approval* with a banner (switch off *Pause on
  approval* to keep going). The next day starts by settling that request (approved → *Execute
  action*), as the engine does.
- **Inspector.** Click a node for its INPUT and OUTPUT on the current day, as a table or JSON:
  the telemetry rows, the feature families, the scores, the at-risk and healthy branches, every
  agent cycle with its route and the guardrail rules that stopped it, the actions taken, the
  approvals, and the ledger's running totals. Each node names its source.
- **Executions log.** Every step of the run, in order, with the replayed date and the agent's
  clock. Click a row to open its node.

## Where the numbers come from

The backend loads the recording with the Streamlit app's own `components.load_bundle` and
computes nothing new:

| Figure | From |
|---|---|
| Per-day counts (drives scored, at risk, waiting for capacity, approvals pending) | `days.parquet`, the engine's recorded rows (`fleet`, `above`, `deferred`, `reviews_pending`) |
| Agent cycles: drive, score, plan, route, guardrail rules, action text | `events.parquet`: `warn`, `cordon`, `migrate`, `drain`, `review_requested` for decisions; `review_approved` / `rejected` / `expired` for settled requests |
| Outcomes that land on a day | `events.parquet`: `prevented`, `warned_failure`, `surprise`, `late_failure`, `false_alarm` |
| Scores at or above the watch line | `risk.parquet` |
| Running totals: prevented, unplanned, false alarms, warning | `days.parquet`; unplanned = `components.unplanned_failures` |
| Net savings, cost with and without the agent | `components.costs_of` → `src/simulator/replay.py` `cost_timeline` |
| Guardrail rules | `configs/guardrails.yaml` |
| SMART counters and features | `configs/features.yaml`, `src/preprocess/smart_mapping.py`; per-drive values from the score cache when given |
| Model card | `model.json`; a recording without one gets the frozen scorer described from the repo by `src/simulator/scorer_card.py` `describe_scorer` |

The older endpoints (`/api/day`, `/api/topology`, `/api/results`, `/api/drive`, ...) are still
there and tested; the canvas uses `/api/meta`, `/api/flow/{day}`, `/api/model` and
`/api/guardrails/{day}`.

`tests/unit/test_web_api.py` checks that the API's savings equal `cost_timeline`,
`savings_breakdown` and the recording's own `meta.json` summary, with the default costs and
with changed ones.

### Order and timing

The recording keeps what happened, not how long each step took. The canvas plays a day in the
engine's order: settled approvals first, then real failures landing, then one agent cycle per
drive, highest score first (`ReplayEngine._run_agent`), then the outcomes. The times in the
cycles and the log are the engine's **simulated clock** (00:00 plus 12 minutes per action
already taken that day, the clock the guardrails see), not measured durations. The animation
speed, the packets on the edges and the layout are presentation only. On a busy day the first
8 cycles play one by one and the rest are shown as one summary step with their counts.

## What it does not do

- **It is read-only.** No writes to the recording, the score cache or `data/audit/`. It never
  scores data, so it adds no line to `data/audit/test_access_log.jsonl`. The tests fail if it
  tries to.
- **No live agent.** The canvas replays the recorded run; it does not run the agent again. The
  Streamlit "Live agent" page, where a person approves actions, needs the daily score cache and
  the gold features, so it stays in Streamlit.
- **Feature values.** The 246 feature values are computed in the gold feature table and are not
  in the recording. The feature node shows the counters they are built from (from the score
  cache when given).
- **Post-action checks.** The engine runs them (data integrity, service continuity, quorum after
  a drain), but the recording keeps only the finished action, so *Verify outcome* shows the
  action as recorded rather than each check's result.
- **No replace step.** The engine's actions are watch, cordon, migrate and drain. Swapping a
  failed drive is part of its outcome, not a separate action.
- **Risk below the watch line.** The recording keeps scores only at or above the watch line
  (`risk.parquet`). Below it, a drive's exact score is shown only when the score cache is
  available.

## Developing

```bash
make web-demo BUNDLE=...                         # backend on :8600
cd web && npm run dev                            # Vite on :5173, /api proxied to :8600 (WEB_API=...)
uv run pytest tests/unit/test_web_api.py
```
