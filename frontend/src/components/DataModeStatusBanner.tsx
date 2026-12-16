import { RefreshCw } from "lucide-react";
import { useDataMode } from "../context/DataModeContext";
import { StateBanner } from "./StateBanner";

export function DataModeStatusBanner() {
  const { mode, setMode, loading, error, liveSnapshot, refreshLive } = useDataMode();

  if (mode === "demo_fixture") {
    return (
      <StateBanner
        variant="demo"
        title="Demo Fixture Mode — Not Live Backend Data"
        description="You are explicitly viewing frontend-only demonstration fixtures. Switch back to Live API mode to inspect responses from http://127.0.0.1:8000."
        action={
          <button type="button" className="btn btn-primary" onClick={() => setMode("live_api")}>
            Switch to Live API
          </button>
        }
      />
    );
  }

  if (error) {
    return (
      <StateBanner
        variant="error"
        title="Local FastAPI Backend Unavailable"
        description={`${error} Ensure \`make api\` (uv run python pipelines/run_api.py) is running on 127.0.0.1:8000.`}
        action={
          <div className="toolbar-group">
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => void refreshLive()}
              disabled={loading}
            >
              <RefreshCw size={14} /> Retry Live API
            </button>
            <button type="button" className="btn" onClick={() => setMode("demo_fixture")}>
              View Demo Fixtures
            </button>
          </div>
        }
      />
    );
  }

  if (loading && !liveSnapshot) {
    return (
      <StateBanner
        variant="loading"
        title="Connecting to Local FastAPI Backend..."
        description="Fetching read-only endpoints via /api/v1/* proxy (127.0.0.1:8000)."
      />
    );
  }

  return null;
}
