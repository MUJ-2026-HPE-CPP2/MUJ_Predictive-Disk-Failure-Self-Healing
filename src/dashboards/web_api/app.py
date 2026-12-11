"""FastAPI app: the replay bundle as JSON, and the built web frontend (web/dist) as static files.

    uv run python -m src.dashboards.web_api.app --bundle data/demo/q3_replay --port 8600

or `make web-demo` (docs/web_frontend.md). Read-only: GET endpoints only.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Response
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from src.dashboards.web_api.flow import flow_day
from src.dashboards.web_api.service import ReplayService

STATIC_DIR = Path(os.environ.get("WEB_STATIC_DIR", "web/dist"))


def create_app(
    bundle_dir: Path, scores_dir: Path | None = None, static_dir: Path | None = STATIC_DIR
) -> FastAPI:
    svc = ReplayService(bundle_dir, scores_dir)
    app = FastAPI(
        title="Self-healing storage: replay API",
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
    )
    app.add_middleware(GZipMiddleware, minimum_size=1000)
    app.state.service = svc

    def day(i: str) -> int:
        try:
            return svc.day_index(i)
        except (ValueError, IndexError) as e:
            raise HTTPException(404, str(e)) from e

    def costs(
        failure_cost: float | None,
        p_save: float | None,
        warn: float | None,
        cordon: float | None,
        migrate: float | None,
        drain: float | None,
    ) -> dict[str, Any]:
        return svc.costs(
            {
                "failure_cost": failure_cost,
                "p_save": p_save,
                "warn": warn,
                "cordon": cordon,
                "migrate": migrate,
                "drain": drain,
            }
        )

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {"ok": True, "days": len(svc.dates), "drives": svc.drives.height}

    @app.get("/api/meta")
    def meta() -> dict[str, Any]:
        return svc.meta_payload()

    @app.get("/api/topology")
    def topology() -> dict[str, Any]:
        return svc.topology()

    @app.get("/api/day/{i}")
    def day_snapshot(i: str) -> dict[str, Any]:
        return svc.day_payload(day(i))

    @app.get("/api/day/{i}/states")
    def day_states(i: str) -> Response:
        """One byte per drive (drive_idx order): the state code of meta.state_codes."""
        return Response(
            svc.states(day(i)),
            media_type="application/octet-stream",
            headers={"Cache-Control": "max-age=3600"},
        )

    @app.get("/api/timeline")
    def timeline(
        failure_cost: float | None = Query(None, ge=0),
        p_save: float | None = Query(None, ge=0, le=1),
        warn: float | None = None,
        cordon: float | None = None,
        migrate: float | None = None,
        drain: float | None = None,
    ) -> dict[str, Any]:
        return svc.timeline(costs(failure_cost, p_save, warn, cordon, migrate, drain))

    @app.get("/api/results/{i}")
    def results(
        i: str,
        failure_cost: float | None = Query(None, ge=0),
        p_save: float | None = Query(None, ge=0, le=1),
        warn: float | None = None,
        cordon: float | None = None,
        migrate: float | None = None,
        drain: float | None = None,
    ) -> dict[str, Any]:
        return svc.results(day(i), costs(failure_cost, p_save, warn, cordon, migrate, drain))

    @app.get("/api/flow/{i}")
    def flow(i: str) -> dict[str, Any]:
        """One day as the workflow canvas plays it (src/dashboards/web_api/flow.py)."""
        return flow_day(svc, day(i))

    @app.get("/api/model")
    def model() -> dict[str, Any]:
        return svc.model_payload()

    @app.get("/api/guardrails/{i}")
    def guardrails(i: str) -> dict[str, Any]:
        return svc.guardrails(day(i))

    @app.get("/api/drive/{drive_id}")
    def drive(drive_id: str, day_: str = Query("0", alias="day")) -> dict[str, Any]:
        try:
            return svc.drive(drive_id, day(day_))
        except KeyError as e:
            raise HTTPException(404, f"no drive {drive_id}") from e

    @app.get("/api/search")
    def search(q: str = "") -> list[str]:
        return svc.search(q)

    if static_dir is not None and (Path(static_dir) / "index.html").exists():
        static = Path(static_dir)
        app.mount("/assets", StaticFiles(directory=static / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str) -> FileResponse:
            f = static / path
            if path and f.is_file() and static in f.resolve().parents:
                return FileResponse(f)
            return FileResponse(static / "index.html")

    return app


def main(argv: list[str] | None = None) -> None:
    import uvicorn

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--bundle", default=os.environ.get("DEMO_BUNDLE_DIR", "data/demo/q3_replay"))
    p.add_argument(
        "--scores",
        default=os.environ.get("DEMO_SCORES_DIR"),
        help="optional daily score cache: adds SMART counters to every drive's tooltip",
    )
    p.add_argument("--static", default=str(STATIC_DIR))
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8600)
    a = p.parse_args(argv)
    app = create_app(Path(a.bundle), Path(a.scores) if a.scores else None, Path(a.static))
    uvicorn.run(app, host=a.host, port=a.port, log_level="info")


if __name__ == "__main__":
    main()
