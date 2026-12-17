"""Process-wide memory cap based on resident memory.

Uses /proc/self/statm on Linux and psutil's unique set size on Windows
when available. Memory-mapped, file-backed pages should not be counted as
private allocations where the platform exposes that distinction.
"""

from __future__ import annotations

import os
import sys
import threading
import time
from collections.abc import Callable

from src.config import load_yaml
from src.logging_config import get_logger

try:
    import psutil
except ImportError:
    psutil = None

logger = get_logger(__name__)

_POLL_INTERVAL_SECONDS = 0.25
MEMORY_LIMIT_EXIT_CODE = 86
_STATM_PATH = "/proc/self/statm"

_watchdog: threading.Thread | None = None


def current_rss_bytes() -> int | None:
    """Return resident private/anonymous memory in bytes if measurable."""
    # Preserve the statm path override used by tests and Linux.
    if _STATM_PATH != "/proc/self/statm":
        try:
            with open(_STATM_PATH, encoding="utf-8") as statm:
                fields = statm.read().split()
                resident_pages = int(fields[1])
                file_backed_pages = int(fields[2])
            return max(0, resident_pages - file_backed_pages) * os.sysconf(
                "SC_PAGE_SIZE"
            )
        except (OSError, ValueError, IndexError, AttributeError):
            return None

    if sys.platform.startswith("linux"):
        try:
            with open(_STATM_PATH, encoding="utf-8") as statm:
                fields = statm.read().split()
                resident_pages = int(fields[1])
                file_backed_pages = int(fields[2])
            return max(0, resident_pages - file_backed_pages) * os.sysconf(
                "SC_PAGE_SIZE"
            )
        except (OSError, ValueError, IndexError, AttributeError):
            return None

    if os.name == "nt" and psutil is not None:
        try:
            # USS measures memory unique to this process, excluding shared
            # resident pages such as many read-only mapped-file pages.
            return int(psutil.Process(os.getpid()).memory_full_info().uss)
        except (OSError, RuntimeError, AttributeError, psutil.Error):
            return None

    return None


def current_rss_breakdown_gb() -> dict[str, float]:
    """Return Linux RSS categories in GiB; other platforms return an empty map."""
    breakdown: dict[str, float] = {}

    if not sys.platform.startswith("linux"):
        return breakdown

    try:
        with open("/proc/self/status", encoding="utf-8") as status:
            for line in status:
                for key in ("RssAnon", "RssFile", "RssShmem"):
                    if line.startswith(key + ":"):
                        breakdown[key] = round(
                            int(line.split()[1]) / 1024**2, 2
                        )
    except (OSError, ValueError, IndexError):
        pass

    return breakdown


def _abort_over_limit(rss_bytes: int, max_bytes: int) -> None:
    logger.error(
        "memory_limit_exceeded",
        rss_gb=round(rss_bytes / 1024**3, 2),
        max_memory_gb=round(max_bytes / 1024**3, 2),
        **current_rss_breakdown_gb(),
        hint="lower the data volume / batch sizes, or raise "
        "configs/data.yaml resource_limits.max_memory_gb",
    )
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(MEMORY_LIMIT_EXIT_CODE)


def _watch_rss(
    max_bytes: int,
    *,
    read_rss: Callable[[], int | None] = current_rss_bytes,
    on_exceeded: Callable[[int, int], None] = _abort_over_limit,
    interval: float = _POLL_INTERVAL_SECONDS,
) -> None:
    """Stop monitoring only after the limit callback has been invoked."""
    while True:
        rss = read_rss()
        if rss is not None and rss > max_bytes:
            on_exceeded(rss, max_bytes)
            return
        time.sleep(interval)


def apply_memory_limit_gb(max_memory_gb: float | None) -> None:
    """Start one watchdog when a positive memory limit can be measured."""
    global _watchdog

    if not max_memory_gb or max_memory_gb <= 0:
        return

    if current_rss_bytes() is None:
        logger.warning(
            "memory_limit_unsupported_on_this_platform",
            requested_max_memory_gb=max_memory_gb,
            reason="private resident memory could not be measured",
        )
        return

    if _watchdog is not None and _watchdog.is_alive():
        return

    max_bytes = int(max_memory_gb * (1024**3))
    _watchdog = threading.Thread(
        target=_watch_rss,
        args=(max_bytes,),
        name="rss-memory-watchdog",
        daemon=True,
    )
    _watchdog.start()

    logger.info(
        "memory_limit_applied",
        max_memory_gb=max_memory_gb,
        enforced_on="private resident memory",
    )


def apply_memory_limit_from_config() -> None:
    """Load the configured memory cap and start monitoring when supported."""
    data_config = load_yaml("data.yaml")
    max_memory_gb = data_config.get("resource_limits", {}).get("max_memory_gb")
    apply_memory_limit_gb(max_memory_gb)