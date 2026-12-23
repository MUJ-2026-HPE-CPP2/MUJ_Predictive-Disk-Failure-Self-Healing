# Q3 2026 self-healing replay demo (packaged)

The recorded playback of the Q3 replay demo: the "Q3 replay" page (the presentation) and
"Under the hood". It needs no Backblaze data; the replay was recorded in the project repository
(`make demo-q3`) and ships here as `data/demo/q3_replay/`. The "Live agent" page is not
included: it steps the engine on the daily score cache and the gold features (several GB).

## Requirements

- Linux or macOS, x86-64 or arm64; about 3 GB of disk for the Python environment.
- [uv](https://docs.astral.sh/uv/) (it fetches Python 3.12 itself):
  `curl -LsSf https://astral.sh/uv/install.sh | sh`
- Internet access for the first install (Python packages from PyPI).

## Install and run

    tar xzf q3-replay-demo-*.tgz
    cd q3-replay-demo-*
    ./run_demo.sh            # first run installs the environment (a few minutes), then starts

Open http://localhost:8501. Options: `./run_demo.sh --server.port 8600` (any Streamlit flag),
`--server.address 0.0.0.0` to reach it from another machine on the network.

To install without starting: `uv sync --frozen --no-dev`.

## Presenting

See `docs/demo_q3_replay.md` (the presenter's guide). The costs in the sidebar are illustrative
assumptions (`configs/demo.yaml`). `VERSION` names the commit the package was built from.
