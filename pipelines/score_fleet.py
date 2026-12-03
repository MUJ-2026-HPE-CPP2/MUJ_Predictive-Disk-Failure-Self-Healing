
"""Entry point for `make score-fleet`.

Runs the latest MLflow-trained model against each drive's most recent
gold-feature row and produces typed, audit-ready PredictionOutput records
plus ActionProposal records for drives flagged above MONITOR.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import polars as pl
import yaml

import mlflow
from src.logging_config import configure_logging, get_logger
from src.models.calibration import IsotonicCalibrator
from src.models.features import select_feature_columns
from src.models.pinned import resolve_serving_run_id
from src.models.serving import (
    join_feature_maturity,
    latest_row_per_drive,
    propose_actions,
    score_latest_drive_day,
)
from src.models.trained_thresholds import action_thresholds_for_run
from src.models.two_stage import load_two_stage
from src.resource_limits import apply_memory_limit_from_config

DATA_CONFIG_PATH = Path("configs/data.yaml")
MODEL_CONFIG_PATH = Path("configs/model.yaml")
AGENT_CONFIG_PATH = Path("configs/agent.yaml")

DEFAULT_JOIN_CHUNK_ROWS = 2_000_000

logger = get_logger(__name__)


def main() -> None:
    configure_logging()
    apply_memory_limit_from_config()

    data_config = yaml.safe_load(DATA_CONFIG_PATH.read_text())
    model_config = yaml.safe_load(MODEL_CONFIG_PATH.read_text())
    agent_config = yaml.safe_load(AGENT_CONFIG_PATH.read_text())

    gold_dir = Path(data_config["gold_dir"])
    silver_dir = Path(data_config["silver_dir"])

    features_path = gold_dir / "features" / "part.parquet"
    metadata_path = silver_dir / "drive_metadata" / "part.parquet"

    if not features_path.exists():
        raise FileNotFoundError(
            f"{features_path} not found; run `make build-features` first."
        )

    if not metadata_path.exists():
        raise FileNotFoundError(
            f"{metadata_path} not found; run `make build-silver` first."
        )

    latest_features = latest_row_per_drive(
        pl.scan_parquet(features_path),
        chunk_rows=data_config.get("resource_limits", {}).get(
            "training_join_chunk_rows",
            DEFAULT_JOIN_CHUNK_ROWS,
        ),
    )

    latest_features = join_feature_maturity(
        latest_features,
        pl.read_parquet(metadata_path),
    )

    mlflow.set_tracking_uri(model_config["mlflow"]["tracking_uri"])

    experiment_name = model_config["mlflow"]["experiment_name"]
    horizon_days = model_config["primary_horizon_days"]

    # Select a model run trained for the configured prediction horizon.
    run_id = resolve_serving_run_id(experiment_name, horizon_days, model_config=model_config)

    # Load the calibrator saved with this exact model run.
    # If unavailable, retain raw scores and continue scoring.
    calibrator = None

    try:
        frozen_spec = mlflow.artifacts.load_dict(
            f"runs:/{run_id}/frozen_spec.json"
        )

        calibration_data = frozen_spec.get("calibrator")

        if calibration_data:
            calibrator = IsotonicCalibrator.from_dict(calibration_data)
            logger.info("calibrator_loaded", run_id=run_id)
        else:
            logger.warning(
                "calibrator_missing_using_raw_scores",
                run_id=run_id,
            )

    except Exception as exc:
        logger.warning(
            "calibrator_unavailable_using_raw_scores",
            run_id=run_id,
            error=str(exc),
        )

    model_type = model_config["model"].get("type", "lightgbm")

    if model_type == "xgboost":
        model = mlflow.xgboost.load_model(f"runs:/{run_id}/model")
    else:
        model = mlflow.lightgbm.load_model(f"runs:/{run_id}/model")

    # Load the second-stage model when applicable.
    two_stage_model = (
        load_two_stage(run_id, model)
        if model_type == "lightgbm"
        else None
    )

    if two_stage_model is not None:
        model = two_stage_model
        logger.info(
            "two_stage_model_loaded",
            run_id=run_id,
            candidate_threshold=two_stage_model.candidate_threshold,
        )

    # Use the shared action-threshold logic so batch scoring and the
    # live agent loop use consistent thresholds.
    action_thresholds = action_thresholds_for_run(
        run_id,
        agent_config["action_thresholds"],
    )

    feature_columns = select_feature_columns(latest_features)
    as_of = dt.datetime.now(dt.UTC)

    predictions = score_latest_drive_day(
        latest_features,
        model,
        feature_columns,
        model_name=model_type,
        model_version=str(model_config["version"]),
        horizon_days=horizon_days,
        as_of=as_of,
        calibrator=calibrator,
    )

    proposals = propose_actions(
        predictions,
        action_thresholds=action_thresholds,
        min_confidence_for_destructive_action=agent_config[
            "feature_confidence"
        ]["min_confidence_for_destructive_action"],
    )

    out_dir = Path(data_config["audit_dir"]) / "predictions"
    out_dir.mkdir(parents=True, exist_ok=True)

    out_path = out_dir / f"{as_of.date().isoformat()}.json"

    out_path.write_text(
        json.dumps(
            {
                "predictions": [
                    prediction.model_dump()
                    for prediction in predictions
                ],
                "action_proposals": [
                    proposal.model_dump()
                    for proposal in proposals
                ],
            },
            indent=2,
            default=str,
        )
    )

    logger.info(
        "fleet_scored",
        drive_count=len(predictions),
        proposal_count=len(proposals),
        run_id=run_id,
        path=str(out_path),
    )


if __name__ == "__main__":
    main()
