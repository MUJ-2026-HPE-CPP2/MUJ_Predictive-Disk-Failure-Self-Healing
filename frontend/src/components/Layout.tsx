import {
  Activity,
  CheckSquare,
  FileText,
  HardDrive,
  History,
  PlaySquare,
  RefreshCw,
  Search,
  Server,
} from "lucide-react";
import { useState, type FormEvent } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { useDataMode } from "../context/DataModeContext";
import { DEMO_ACTIONS, DEMO_DRIVES, DEMO_METADATA } from "../fixtures/demoData";

const PAGE_HEADERS: Array<{ match: (path: string) => boolean; title: string; subtitle: string }> = [
  {
    match: (p) => p === "/",
    title: "Operations",
    subtitle: "Fleet health summary, risk distribution, MAPE-K pipeline, and live cycle control",
  },
  {
    match: (p) => p.startsWith("/drive-logs"),
    title: "Drive Logs",
    subtitle: "Searchable prediction & telemetry logs from the active data source",
  },
  {
    match: (p) => p.startsWith("/actions"),
    title: "Actions",
    subtitle: "Pending approval queue, decided actions, and LangGraph resume recovery",
  },
  {
    match: (p) => p.startsWith("/approvals"),
    title: "Approvals",
    subtitle: "Human-in-the-loop review queue for guardrail-stopped or uncertain actions",
  },
  {
    match: (p) => p.startsWith("/sites"),
    title: "Sites",
    subtitle: "Datacenter, vault failure-domain, storage pod, and 17+3 tome hierarchy",
  },
  {
    match: (p) => p.startsWith("/history"),
    title: "History",
    subtitle: "Decision audit trail, provisional vs. final trust trend, and guardrail compliance",
  },
  {
    match: (p) => p.startsWith("/drives"),
    title: "Drive Details",
    subtitle: "Individual drive risk indicators, telemetry, and decision timeline",
  },
];

export function Layout() {
  const location = useLocation();
  const navigate = useNavigate();
  const [driveJump, setDriveJump] = useState("");
  const { mode, setMode, liveSnapshot, apiReachable, loading, error, refreshLive } = useDataMode();

  const pendingCount =
    mode === "demo_fixture"
      ? DEMO_ACTIONS.filter((a) => a.status === "pending").length
      : (liveSnapshot?.pendingActions.length ?? 0);

  const defaultDriveId =
    mode === "demo_fixture"
      ? DEMO_DRIVES[0].drive_id
      : (liveSnapshot?.fleetState?.drives[0]?.drive_id ??
          liveSnapshot?.predictions[0]?.drive_id ??
          DEMO_DRIVES[0].drive_id);

  const header = PAGE_HEADERS.find((h) => h.match(location.pathname)) ?? PAGE_HEADERS[0];

  const handleJump = (event: FormEvent) => {
    event.preventDefault();
    const target = driveJump.trim();
    if (!target) {
      return;
    }
    navigate(`/drives/${encodeURIComponent(target)}`);
    setDriveJump("");
  };

  return (
    <div className="app-shell">
      <aside className="sidebar" aria-label="Primary Navigation">
        <div className="sidebar-brand">
          <div className="brand-bar" />
          <div className="brand-title">HPE Drive Health</div>
          <div className="brand-sub">Autonomous Operations Console</div>
        </div>

        <nav className="sidebar-nav">
          <div className="nav-section-label">Console</div>
          <NavLink to="/" end className={({ isActive }) => `nav-link ${isActive ? "active" : ""}`}>
            <span className="nav-link-left">
              <Activity size={16} />
              Operations
            </span>
          </NavLink>
          <NavLink
            to="/drive-logs"
            className={({ isActive }) => `nav-link ${isActive ? "active" : ""}`}
          >
            <span className="nav-link-left">
              <FileText size={16} />
              Drive Logs
            </span>
          </NavLink>
          <NavLink
            to="/actions"
            className={({ isActive }) => `nav-link ${isActive ? "active" : ""}`}
          >
            <span className="nav-link-left">
              <PlaySquare size={16} />
              Actions
            </span>
          </NavLink>
          <NavLink
            to="/approvals"
            className={({ isActive }) => `nav-link ${isActive ? "active" : ""}`}
          >
            <span className="nav-link-left">
              <CheckSquare size={16} />
              Approvals
            </span>
            {pendingCount > 0 ? <span className="nav-count">{pendingCount}</span> : null}
          </NavLink>

          <div className="nav-section-label">Infrastructure & Audit</div>
          <NavLink to="/sites" className={({ isActive }) => `nav-link ${isActive ? "active" : ""}`}>
            <span className="nav-link-left">
              <Server size={16} />
              Sites
            </span>
          </NavLink>
          <NavLink
            to="/history"
            className={({ isActive }) => `nav-link ${isActive ? "active" : ""}`}
          >
            <span className="nav-link-left">
              <History size={16} />
              History
            </span>
          </NavLink>
          <NavLink
            to={`/drives/${encodeURIComponent(defaultDriveId)}`}
            className={({ isActive }) =>
              `nav-link ${isActive || location.pathname.startsWith("/drives") ? "active" : ""}`
            }
          >
            <span className="nav-link-left">
              <HardDrive size={16} />
              Drive Details
            </span>
          </NavLink>
        </nav>

        <div className="sidebar-footer">
          <div className="mode-card">
            <div className="mode-card-title">
              <span
                className="mode-dot"
                style={{
                  background:
                    mode === "demo_fixture"
                      ? "var(--status-watch)"
                      : apiReachable
                        ? "var(--hpe-green)"
                        : "var(--status-critical)",
                }}
              />
              {mode === "demo_fixture"
                ? "Demo Fixtures"
                : apiReachable
                  ? "Live Local API"
                  : "Live API Offline"}
            </div>
            <div className="mode-card-copy">
              {mode === "demo_fixture"
                ? "Viewing frontend-only demonstration fixtures. Switch to Live API anytime."
                : "Connected via Vite proxy (/api → 127.0.0.1:8000). Read-only GET sync."}
            </div>
          </div>
        </div>
      </aside>

      <div className="main-area">
        <header className="topbar">
          <div className="topbar-title-group">
            <h1>{header.title}</h1>
            <p>{header.subtitle}</p>
          </div>

          <div className="topbar-right">
            {mode === "demo_fixture" ? (
              <span className="demo-pill" title={DEMO_METADATA.lastUpdatedLabel}>
                DEMO FIXTURE · NOT LIVE TELEMETRY
              </span>
            ) : error ? (
              <span className="offline-pill">LIVE API · OFFLINE</span>
            ) : (
              <span className="live-pill">LIVE API · 127.0.0.1:8000</span>
            )}

            <div className="mode-switch" role="group" aria-label="Data source mode">
              <button
                type="button"
                className={mode === "live_api" ? "active" : ""}
                onClick={() => setMode("live_api")}
              >
                Live API
              </button>
              <button
                type="button"
                className={mode === "demo_fixture" ? "active" : ""}
                onClick={() => setMode("demo_fixture")}
              >
                Demo Fixtures
              </button>
            </div>

            {mode === "live_api" ? (
              <button
                type="button"
                className="btn"
                onClick={() => void refreshLive()}
                disabled={loading}
                title="Refresh read-only backend endpoints"
              >
                <RefreshCw size={13} />
                {loading ? "Syncing..." : "Refresh"}
              </button>
            ) : null}

            <form className="quick-jump" onSubmit={handleJump}>
              <Search size={14} color="#9aa4af" />
              <input
                type="text"
                value={driveJump}
                onChange={(e) => setDriveJump(e.target.value)}
                placeholder="Inspect drive ID (e.g. D-1042)"
                aria-label="Inspect drive ID"
              />
            </form>
          </div>
        </header>

        <main className="page-content">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
