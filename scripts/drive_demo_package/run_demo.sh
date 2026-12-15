#!/usr/bin/env bash
# Start the packaged Single-Drive 90-Day MAPE-K Story demo (INSTALL.md).
set -euo pipefail
cd "$(dirname "$0")"
command -v uv >/dev/null || {
    echo "uv is required: curl -LsSf https://astral.sh/uv/install.sh | sh" >&2
    exit 1
}
uv sync --frozen --no-dev --quiet
exec uv run --frozen --no-dev streamlit run src/dashboards/drive_story/app.py "$@"
