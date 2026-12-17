"""
High-level ingestion orchestrator and command-line interface (CLI).

Run from the project root to ingest initial historical data, incremental
synthetic ticks, or a custom CSV dataset into Apache HBase:

    python -m src.ingestion.ingestion --mode initial --count 3000
"""

import argparse
from pathlib import Path
from typing import List, Optional

from config.settings import DEFAULT_SYMBOLS
from src.data.data_generator import generate_synthetic_ticks
from src.data.dataset_loader import load_csv_dataset, prepare_default_dataset
from src.ingestion.batch_ingestion import ingest_dataframe_to_hbase
from src.ingestion.replay import replay_dataframe_chunks
from src.utils.logger import get_logger

logger = get_logger(__name__)


def run_initial_ingestion(
    symbols: Optional[List[str]] = None,
    prefer_yfinance: bool = True,
    synthetic_count: int = 3000,
    batch_size: int = 500,
) -> dict:
    """Load/prepare the default dataset and ingest it into HBase without wiping prior data."""
    df, description = prepare_default_dataset(
        symbols=symbols or DEFAULT_SYMBOLS,
        prefer_yfinance=prefer_yfinance,
        synthetic_count=synthetic_count,
    )
    stats = ingest_dataframe_to_hbase(
        df,
        batch_size=batch_size,
        clean_first=True,
        run_label="initial_dataset_ingestion",
    )
    stats["dataset_description"] = description
    return stats


def run_incremental_synthetic_ingestion(
    symbols: Optional[List[str]] = None,
    count: int = 600,
    batch_size: int = 500,
) -> dict:
    """Generate fresh synthetic ticks anchored near current time and append to HBase."""
    df = generate_synthetic_ticks(
        symbols=symbols or DEFAULT_SYMBOLS,
        num_ticks=count,
        seed=None,
        source_label="synthetic_incremental_batch",
        trade_id_prefix="INC",
    )
    return ingest_dataframe_to_hbase(
        df,
        batch_size=batch_size,
        clean_first=True,
        run_label="incremental_synthetic_ingestion",
    )


def run_csv_ingestion(csv_path: str, batch_size: int = 500, replay: bool = False) -> dict:
    """Ingest a local CSV file into HBase (either all at once or in replay chunks)."""
    df = load_csv_dataset(Path(csv_path))
    if not replay:
        return ingest_dataframe_to_hbase(
            df,
            batch_size=batch_size,
            clean_first=True,
            run_label=f"csv_ingestion:{Path(csv_path).name}",
        )

    total_succeeded = 0
    total_failed = 0
    total_duration = 0.0
    last_stats = {}
    for chunk_stats in replay_dataframe_chunks(df, chunk_size=min(100, batch_size), delay_sec=0.1):
        total_succeeded += chunk_stats["succeeded"]
        total_failed += chunk_stats["failed"]
        total_duration += chunk_stats["duration_sec"]
        last_stats = chunk_stats

    return {
        "run_label": f"csv_replay:{Path(csv_path).name}",
        "input_rows": len(df),
        "succeeded": total_succeeded,
        "failed": total_failed,
        "duration_sec": round(total_duration, 4),
        "throughput_rps": round(total_succeeded / max(1e-6, total_duration), 2),
        "last_chunk": last_stats,
    }


def main():
    parser = argparse.ArgumentParser(description="Ingest stock tick data into Apache HBase.")
    parser.add_argument(
        "--mode",
        choices=["initial", "synthetic", "csv"],
        default="initial",
        help="Ingestion source mode.",
    )
    parser.add_argument("--count", type=int, default=3000, help="Number of synthetic ticks.")
    parser.add_argument("--batch-size", type=int, default=500, help="HBase write batch size.")
    parser.add_argument("--csv-path", type=str, default="", help="Path to CSV file for csv mode.")
    parser.add_argument("--no-yfinance", action="store_true", help="Skip Yahoo Finance download.")
    parser.add_argument("--replay", action="store_true", help="Replay CSV in chunks.")
    args = parser.parse_args()

    if args.mode == "initial":
        result = run_initial_ingestion(
            prefer_yfinance=not args.no_yfinance,
            synthetic_count=args.count,
            batch_size=args.batch_size,
        )
    elif args.mode == "synthetic":
        result = run_incremental_synthetic_ingestion(
            count=args.count,
            batch_size=args.batch_size,
        )
    else:
        if not args.csv_path:
            raise SystemExit("--csv-path is required when --mode=csv")
        result = run_csv_ingestion(args.csv_path, batch_size=args.batch_size, replay=args.replay)

    print("Ingestion result:", result)


if __name__ == "__main__":
    main()
