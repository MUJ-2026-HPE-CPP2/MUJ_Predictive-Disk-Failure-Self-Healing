
"""SPIKE, not part of the pipeline: the train-split extraction done in DuckDB.

Compares against `pipelines/train_model.py`'s `--stage extract-split --split
train`, which builds the same arrays with Polars.

This script measures peak resident memory and runtime, and can compare the
DuckDB output against the Polars feature matrix.

The negative-row sample uses a DuckDB hash, not Polars' hash. The kept
negatives therefore differ from the Polars pipeline's. Use `--uncapped` to
compare the full split exactly.

Usage:

    uv run python pipelines/spike_duckdb_extract.py \
        --work-dir data/tmp/train_model_frame_XXXX --memory-limit 8GB

Writes `x_train.duckdb.npy` and `y_train.duckdb.npy` next to the frame.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

try:
    import resource
except ImportError:  # Windows does not provide the resource module.
    resource = None

import duckdb
import numpy as np
import polars as pl
import pyarrow.parquet as pq

from src.models.features import feature_matrix

FLOAT_BATCH_ROWS = 500_000
HASH_BUCKET = 1_000_000


def _quote(identifier: str) -> str:
    return '"' + identifier.replace('"', '""') + '"'


def _peak_rss_mb() -> float:
    """Return peak resident memory in MiB on Linux and Windows."""
    if resource is not None:
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss

        # Linux reports ru_maxrss in KiB; macOS reports bytes.
        if sys.platform == "darwin":
            return round(peak / (1024 * 1024), 1)

        return round(peak / 1024, 1)

    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        counters = PROCESS_MEMORY_COUNTERS()
        counters.cb = ctypes.sizeof(counters)

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        psapi = ctypes.WinDLL("psapi", use_last_error=True)

        kernel32.GetCurrentProcess.restype = wintypes.HANDLE

        get_memory_info = psapi.GetProcessMemoryInfo
        get_memory_info.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(PROCESS_MEMORY_COUNTERS),
            wintypes.DWORD,
        ]
        get_memory_info.restype = wintypes.BOOL

        process = kernel32.GetCurrentProcess()

        if not get_memory_info(
            process,
            ctypes.byref(counters),
            counters.cb,
        ):
            raise ctypes.WinError(ctypes.get_last_error())

        return round(counters.PeakWorkingSetSize / (1024 * 1024), 1)

    raise OSError(
        "Peak memory measurement is unsupported on this platform."
    )


def _sample_predicate(
    label_counts: dict[int, int],
    *,
    max_rows: int | None,
) -> str | None:
    """SQL twin of the training sample predicate using DuckDB's hash."""
    if max_rows is None:
        return None

    n_positive = label_counts.get(1, 0)
    n_negative = label_counts.get(0, 0)

    if n_positive + n_negative <= max_rows:
        return None

    target_negative = max(0, max_rows - n_positive)
    keep_fraction = (
        min(1.0, target_negative / n_negative)
        if n_negative
        else 1.0
    )
    cutoff = int(keep_fraction * HASH_BUCKET)

    return (
        f"(label = 1 OR (hash(drive_id) % {HASH_BUCKET} "
        f"+ hash(date) % {HASH_BUCKET}) % {HASH_BUCKET} < {cutoff})"
    )


def extract_train_duckdb(
    frame_path: Path,
    feature_columns: list[str],
    out_dir: Path,
    *,
    memory_limit: str,
    temp_dir: Path,
    max_train_rows: int | None,
) -> dict:
    t0 = time.perf_counter()
    temp_dir.mkdir(parents=True, exist_ok=True)

    con = duckdb.connect()

    try:
        con.execute(f"SET memory_limit = '{memory_limit}'")
        con.execute(f"SET temp_directory = '{temp_dir.as_posix()}'")
        con.execute("SET threads = 2")

        source = f"read_parquet('{frame_path.as_posix()}')"

        counts = dict(
            con.execute(
                f"SELECT label, count(*) FROM {source} "
                "WHERE split = 'train' GROUP BY label"
            ).fetchall()
        )

        predicate = _sample_predicate(
            counts,
            max_rows=max_train_rows,
        )

        where = "split = 'train'"
        if predicate:
            where += f" AND {predicate}"

        select_cols = ", ".join(
            f"COALESCE(CAST({_quote(column)} AS FLOAT), 0.0) "
            f"AS {_quote(column)}"
            for column in feature_columns
        )

        part_path = out_dir / "_train_part.duckdb.parquet"

        # Stream the filtered rows to Parquet.
        con.execute(
            f"COPY (SELECT {select_cols}, label::FLOAT AS label "
            f"FROM {source} WHERE {where} ORDER BY drive_id, date) "
            f"TO '{part_path.as_posix()}' "
            "(FORMAT parquet, COMPRESSION zstd)"
        )

        t_written = time.perf_counter()

        row_count = pq.ParquetFile(part_path).metadata.num_rows

        x = np.empty(
            (row_count, len(feature_columns)),
            dtype=np.float32,
        )
        y = np.empty(row_count, dtype=np.float32)

        offset = 0

        for batch in pq.ParquetFile(part_path).iter_batches(
            batch_size=FLOAT_BATCH_ROWS
        ):
            n = batch.num_rows

            for j in range(len(feature_columns)):
                x[offset : offset + n, j] = (
                    batch.column(j).to_numpy(zero_copy_only=False)
                )

            y[offset : offset + n] = (
                batch.column(len(feature_columns)).to_numpy(
                    zero_copy_only=False
                )
            )

            offset += n

        part_path.unlink()

        np.save(out_dir / "x_train.duckdb.npy", x)
        np.save(out_dir / "y_train.duckdb.npy", y)

    finally:
        con.close()

    return {
        "row_count": row_count,
        "sample_predicate": predicate,
        "label_counts": {str(k): v for k, v in counts.items()},
        "duckdb_write_seconds": round(t_written - t0, 2),
        "total_seconds": round(time.perf_counter() - t0, 2),
        "peak_rss_mb": _peak_rss_mb(),
    }


def compare_with_polars(
    frame_path: Path,
    feature_columns: list[str],
    out_dir: Path,
) -> dict:
    """Compare the uncapped train split against the Polars feature matrix."""
    reference = (
        pl.scan_parquet(frame_path)
        .filter(pl.col("split") == "train")
        .select(["drive_id", "date", *feature_columns, "label"])
        .sort(["drive_id", "date"])
        .collect()
    )

    x_ref = feature_matrix(reference, feature_columns)
    y_ref = reference["label"].cast(pl.Float32).to_numpy()

    x_duck = np.load(out_dir / "x_train.duckdb.npy")
    y_duck = np.load(out_dir / "y_train.duckdb.npy")

    same_shape = (
        x_ref.shape == x_duck.shape
        and y_ref.shape == y_duck.shape
    )

    return {
        "reference_shape": list(x_ref.shape),
        "duckdb_shape": list(x_duck.shape),
        "same_shape": same_shape,
        "features_identical": bool(
            same_shape
            and np.array_equal(x_ref, x_duck, equal_nan=True)
        ),
        "labels_identical": bool(
            same_shape
            and np.array_equal(y_ref, y_duck, equal_nan=True)
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__.split("\n\n")[0]
    )

    parser.add_argument("--work-dir", type=Path, required=True)
    parser.add_argument("--memory-limit", default="8GB")
    parser.add_argument("--temp-dir", type=Path, default=None)
    parser.add_argument("--max-train-rows", type=int, default=5_000_000)
    parser.add_argument(
        "--uncapped",
        action="store_true",
        help="Keep every train row.",
    )
    parser.add_argument(
        "--compare",
        action="store_true",
        help=(
            "Also compare output against Polars, uncapped. "
            "Only for data small enough to hold twice in memory."
        ),
    )

    args = parser.parse_args()

    frame_path = args.work_dir / "frame.parquet"

    feature_columns = json.loads(
        (args.work_dir / "frame_meta.json").read_text()
    )["feature_columns"]

    temp_dir = args.temp_dir or args.work_dir / "_duckdb_spill"

    max_rows = (
        None
        if (args.uncapped or args.compare)
        else args.max_train_rows
    )

    result = extract_train_duckdb(
        frame_path,
        feature_columns,
        args.work_dir,
        memory_limit=args.memory_limit,
        temp_dir=temp_dir,
        max_train_rows=max_rows,
    )

    print(json.dumps({"duckdb": result}, indent=2))

    if args.compare:
        comparison = compare_with_polars(
            frame_path,
            feature_columns,
            args.work_dir,
        )
        print(json.dumps({"comparison": comparison}, indent=2))


if __name__ == "__main__":
    main()
