"""Build the standalone single-drive 90-day MAPE-K story bundle (`make demo-drive-story`).

Extracts a curated set of drives from `data/demo/q3_replay/` (covering warn, cordon,
migrate, drain, and guardrail-stopped human approval) into a tiny, self-contained bundle
under `data/demo/q3_drive_story/` so the Streamlit app and `.tgz` export run anywhere
without needing the full fleet replay or daily score cache.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
from pathlib import Path
from typing import Any

import polars as pl

from src.resource_limits import apply_memory_limit_from_config

DEFAULT_REPLAY_DIR = Path("data/demo/q3_replay")
DEFAULT_SCORES_DIR = Path("data/tmp/demo_q3/daily_scores")
DEFAULT_OUT_DIR = Path("data/demo/q3_drive_story")

CURATED_DRIVES: tuple[dict[str, str], ...] = (
    {
        "drive_id": "2AGME2VY",
        "tier_badge": "WARN",
        "headline": "Put on watch, never escalated before failing",
        "story_note": (
            "Crossed the warn threshold on Jul 01 and remained monitored, "
            "demonstrating a non-destructive watch tier."
        ),
    },
    {
        "drive_id": "ZLW18ESX",
        "tier_badge": "CORDON",
        "headline": "Failure prevented with a cordon",
        "story_note": (
            "Cordoned on Jul 02 (no new writes) and failed safely 30 days later on Aug 01."
        ),
    },
    {
        "drive_id": "VKH9THBX",
        "tier_badge": "MIGRATE",
        "headline": "Failure prevented with a migrate",
        "story_note": (
            "Data migrated off ahead of failure; planned swap avoided an unplanned outage."
        ),
    },
    {
        "drive_id": "98N0B00WV97G",
        "tier_badge": "MIGRATE · 30D LEAD",
        "headline": "Spotted 30 days early (longest warning)",
        "story_note": (
            "Migrated on Jul 02, a full 30 days before failing on Aug 01."
        ),
    },
    {
        "drive_id": "44G0B019V4MJ",
        "tier_badge": "DRAIN",
        "headline": "Failure prevented with a drain",
        "story_note": (
            "Crossed the highest-confidence drain cutoff on Aug 09 and was drained 27 days "
            "before failing on Sep 05."
        ),
    },
    {
        "drive_id": "ZHZ3EXFH",
        "tier_badge": "DRAIN · GUARDRAIL",
        "headline": "Drain stopped by HARD_MAX_DRAINS, approved by human",
        "story_note": (
            "Agent proposed a drain on Jul 01; HARD_MAX_DRAINS routed it to human review "
            "and an operator approved it on Jul 02."
        ),
    },
)

EXTRA_SCORE_COLS = (
    "power_on_hours",
    "command_timeout",
    "reallocation_event_count",
)


def _enrich_from_daily_scores(
    timeseries: pl.DataFrame,
    drive_ids: list[str],
    dates: list[str],
    scores_dir: Path,
) -> pl.DataFrame:
    """Attach optional extra SMART columns from `daily_scores` when available."""
    paths = [scores_dir / f"date={d}.parquet" for d in dates]
    existing = [p for p in paths if p.exists()]
    if not existing:
        return timeseries

    scan = pl.scan_parquet(existing)
    schema_names = set(scan.collect_schema().names())
    extra = [c for c in EXTRA_SCORE_COLS if c in schema_names]
    if not extra:
        return timeseries

    enriched = (
        scan.filter(pl.col("drive_id").is_in(drive_ids))
        .select("drive_id", "date", *extra)
        .collect()
    )
    if enriched.is_empty():
        return timeseries
    return timeseries.join(enriched, on=["drive_id", "date"], how="left")


def build_bundle(
    replay_dir: Path = DEFAULT_REPLAY_DIR,
    scores_dir: Path = DEFAULT_SCORES_DIR,
    out_dir: Path = DEFAULT_OUT_DIR,
) -> dict[str, Any]:
    """Extract curated drives into a standalone, portable bundle under `out_dir`."""
    meta = json.loads((replay_dir / "meta.json").read_text())
    drive_ids = [d["drive_id"] for d in CURATED_DRIVES]

    drives = (
        pl.read_parquet(replay_dir / "drives.parquet")
        .filter(pl.col("drive_id").is_in(drive_ids))
        .sort("drive_id")
    )
    events = (
        pl.read_parquet(replay_dir / "events.parquet")
        .filter(pl.col("drive_id").is_in(drive_ids))
        .sort(["drive_id", "date"])
    )
    timeseries = (
        pl.read_parquet(replay_dir / "spotlight.parquet")
        .filter(pl.col("drive_id").is_in(drive_ids))
        .sort(["drive_id", "date"])
    )
    timeseries = _enrich_from_daily_scores(
        timeseries, drive_ids, meta["dates"], scores_dir
    )

    out_dir.mkdir(parents=True, exist_ok=True)
    drives.write_parquet(out_dir / "drives.parquet", compression="zstd")
    events.write_parquet(out_dir / "events.parquet", compression="zstd")
    timeseries.write_parquet(out_dir / "timeseries.parquet", compression="zstd")

    story_meta: dict[str, Any] = {
        "title": "Q3 2026 Single-Drive MAPE-K Story",
        "created": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "scorer": meta["scorer"],
        "model_dir": meta["model_dir"],
        "action_thresholds": meta["action_thresholds"],
        "settings": meta["settings"],
        "costs": meta["costs"],
        "dates": meta["dates"],
        "curated_drives": list(CURATED_DRIVES),
    }
    (out_dir / "meta.json").write_text(json.dumps(story_meta, indent=2))
    return {
        "out_dir": str(out_dir),
        "drives": drives.height,
        "timeseries_rows": timeseries.height,
        "events": events.height,
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--replay-dir", type=Path, default=DEFAULT_REPLAY_DIR)
    parser.add_argument("--scores-dir", type=Path, default=DEFAULT_SCORES_DIR)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT_DIR)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    apply_memory_limit_from_config()
    args = parse_args(argv)
    summary = build_bundle(
        replay_dir=args.replay_dir,
        scores_dir=args.scores_dir,
        out_dir=args.out,
    )
    print(
        f"wrote {summary['out_dir']}: {summary['drives']} drives, "
        f"{summary['timeseries_rows']} daily rows, {summary['events']} events"
    )


if __name__ == "__main__":
    main()
