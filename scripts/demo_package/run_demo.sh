#!/usr/bin/env bash
# Start the packaged Q3 replay demo (INSTALL.md). Extra arguments go to `streamlit run`.
set -euo pipefail
cd "$(dirname "$0")"
command -v uv >/dev/null || {
    echo "uv is required: curl -LsSf https://astral.sh/uv/install.sh | sh" >&2
    exit 1
}
uv sync --frozen --no-dev --quiet
exec uv run --frozen --no-dev streamlit run src/dashboards/demo/app.py "$@"
