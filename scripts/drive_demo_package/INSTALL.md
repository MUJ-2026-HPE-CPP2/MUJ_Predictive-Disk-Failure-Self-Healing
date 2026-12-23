# Q3 2026 Single-Drive 90-Day MAPE-K Story Demo (Packaged)

A self-contained, day-by-day Streamlit demonstration of curated hard disks across the
`warn`, `cordon`, `migrate`, and `drain` action tiers over 92 days of Q3 2026. All
telemetry, model scores, and agent events ship in `data/demo/q3_drive_story/`.

## Requirements

- Linux or macOS, x86-64 or arm64.
- [uv](https://docs.astral.sh/uv/):
  `curl -LsSf https://astral.sh/uv/install.sh | sh`
- Internet access for the first `uv sync` install.

## Install and run

    tar xzf q3-drive-story-demo-*.tgz
    cd q3-drive-story-demo-*
    ./run_demo.sh

Open http://localhost:8501 (or pass `--server.port 8600` / `--server.address 0.0.0.0`).
