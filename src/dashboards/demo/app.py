"""The Q3 2026 replay demo (`make demo-q3-app`; docs/demo_q3_replay.md).

Three pages: the recorded replay (the presentation), the live agent (step it yourself,
approve what the guardrails stop), and under the hood (model quality, guardrails, caveats).
Run from the repository root so the relative data paths resolve. The live page is listed
only when its daily score cache exists (not in a `make demo-q3-package` copy).
"""

from __future__ import annotations

from pathlib import Path

import streamlit as st

from src.dashboards.demo.view import SCORES_DIR
from src.resource_limits import apply_memory_limit_from_config

apply_memory_limit_from_config()

st.set_page_config(
    page_title="Self-healing storage · Q3 2026 replay",
    page_icon=":material/storage:",
    layout="wide",
    initial_sidebar_state="collapsed",
)

pages = Path(__file__).parent / "pages"
replay = st.Page(
    pages / "replay.py", title="Q3 replay", icon=":material/play_circle:", default=True
)
live = st.Page(pages / "live.py", title="Live agent", icon=":material/smart_toy:")
under_the_hood = st.Page(
    pages / "under_the_hood.py", title="Under the hood", icon=":material/insights:"
)
# The live page steps the engine on the daily score cache and the gold features. A packaged
# copy of the demo (`make demo-q3-package`) carries only the recorded replay, so it has no
# live page.
has_live = SCORES_DIR.is_dir() and any(SCORES_DIR.iterdir())
st.navigation(
    [replay, live, under_the_hood] if has_live else [replay, under_the_hood],
    position="top",
).run()
