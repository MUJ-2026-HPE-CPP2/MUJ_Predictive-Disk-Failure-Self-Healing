
"""Structured logging configuration with repository-relative paths.

Provides structured JSON logs and readable console logs while ensuring that
repository paths are written in a machine-independent, repo-relative format.
"""

from __future__ import annotations

import logging
import warnings
from collections.abc import Mapping, MutableMapping
from pathlib import Path
from typing import Any

import structlog

from src.repo_paths import relativize_text, repo_relative


def _relativize(value: Any) -> Any:
    """Normalize paths and recursively process structured log values."""
    if isinstance(value, Path):
        return repo_relative(value) if value.is_absolute() else value.as_posix()

    if isinstance(value, str):
        return relativize_text(value)

    if isinstance(value, dict):
        return {key: _relativize(item) for key, item in value.items()}

    if isinstance(value, list | tuple):
        return type(value)(_relativize(item) for item in value)

    return value


def relativize_paths(
    _logger: Any, _method: str, event_dict: MutableMapping[str, Any]
) -> Mapping[str, Any]:
    """Structlog processor that rewrites paths in log events."""
    return {key: _relativize(value) for key, value in event_dict.items()}


def _install_stdlib_hooks() -> None:
    """Rewrite repository paths in standard-library logs and warnings."""
    if getattr(logging, "_repo_relative_paths", False):
        return

    make_record = logging.getLogRecordFactory()

    def record_factory(*args: Any, **kwargs: Any) -> logging.LogRecord:
        record = make_record(*args, **kwargs)

        try:
            message = record.getMessage()
        except Exception:
            return record

        relative = relativize_text(message)
        if relative != message:
            record.msg, record.args = relative, None

        return record

    logging.setLogRecordFactory(record_factory)

    original_formatwarning = warnings.formatwarning

    def formatwarning(message, category, filename, lineno, line=None):
        return relativize_text(
            original_formatwarning(message, category, filename, lineno, line)
        )

    warnings.formatwarning = formatwarning
    logging._repo_relative_paths = True  # type: ignore[attr-defined]


def configure_logging(*, json_output: bool = False) -> None:
    """Configure structured logging with repository-relative paths.

    JSON mode emits newline-delimited JSON. The default mode uses a
    human-readable console renderer.
    """
    _install_stdlib_hooks()

    renderer = (
        structlog.processors.JSONRenderer()
        if json_output
        else structlog.dev.ConsoleRenderer()
    )

    structlog.configure(
        processors=[
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.StackInfoRenderer(),
            relativize_paths,
            renderer,
        ],
        wrapper_class=structlog.make_filtering_bound_logger(logging.INFO),
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )


def get_logger(name: str) -> structlog.typing.FilteringBoundLogger:
    """Return a structured logger for the given name."""
    return structlog.get_logger(name)
