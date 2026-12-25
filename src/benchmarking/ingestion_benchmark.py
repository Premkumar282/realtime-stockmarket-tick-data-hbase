"""
Reproducible HBase ingestion throughput benchmarking.

Measures actual write throughput (records/sec) and duration against Apache HBase
across dataset sizes (e.g., 10,000; 100,000; 500,000; 1,000,000) and compares
different Thrift batch sizes to demonstrate the performance benefit of batching.
"""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import time
from typing import List, Optional
import pandas as pd

from config.hbase_config import HBaseConfig, get_hbase_config
from config.settings import BENCHMARKS_DIR, DEFAULT_SYMBOLS
from src.data.data_generator import generate_synthetic_ticks
from src.database.hbase_client import HBaseClient
from src.database.table_manager import TableManager
from src.ingestion.batch_ingestion import ingest_dataframe_to_hbase
from src.utils.logger import get_logger

logger = get_logger(__name__)

BENCHMARK_TABLE = "stock_ticks_benchmark"


def run_ingestion_benchmark(
    sizes: Optional[List[int]] = None,
    batch_sizes_to_compare: Optional[List[int]] = None,
    cleanup_table: bool = True,
) -> dict:
    """
    Execute real HBase ingestion benchmarks and save results to `results/benchmarks/`.

    Note: Uses a dedicated `stock_ticks_benchmark` table so the primary
    `stock_ticks` market table is not polluted with benchmark rows.
    """
    target_sizes = sizes or [10_000, 100_000, 500_000, 1_000_000]
    batch_compare = batch_sizes_to_compare or [100, 500, 2000]

    cfg = get_hbase_config()
    client = HBaseClient(cfg)
    tm = TableManager(client, cfg)

    status = client.check_connection()
    if not status["connected"]:
        raise RuntimeError(f"Cannot run HBase ingestion benchmark: {status['error']}")

    scale_results = []
    for n in target_sizes:
        tm.delete_table_if_exists(BENCHMARK_TABLE)
        tm.ensure_table(BENCHMARK_TABLE)

        logger.info("Generating %d synthetic ticks for ingestion benchmark...", n)
        gen_start = time.perf_counter()
        df = generate_synthetic_ticks(
            symbols=DEFAULT_SYMBOLS,
            num_ticks=n,
            seed=100 + n,
            source_label="benchmark_ingestion",
            trade_id_prefix=f"BM{n}",
        )
        gen_sec = round(time.perf_counter() - gen_start, 3)

        try:
            stats = ingest_dataframe_to_hbase(
                df,
                client=client,
                config=cfg,
                table_name=BENCHMARK_TABLE,
                batch_size=1000,
                clean_first=False,  # already freshly generated and valid
                record_history=False,
                run_label=f"benchmark_{n}",
            )
            scale_results.append(
                {
                    "target_records": n,
                    "status": "completed",
                    "processed": stats["processed"],
                    "succeeded": stats["succeeded"],
                    "failed": stats["failed"],
                    "batch_size": 1000,
                    "duration_sec": stats["duration_sec"],
                    "throughput_rps": stats["throughput_rps"],
                    "data_gen_sec": gen_sec,
                    "notes": "",
                }
            )
        except Exception as exc:
            logger.error("Benchmark failed at %d records: %s", n, exc)
            scale_results.append(
                {
                    "target_records": n,
                    "status": "not_completed",
                    "processed": 0,
                    "succeeded": 0,
                    "failed": n,
                    "batch_size": 1000,
                    "duration_sec": 0.0,
                    "throughput_rps": 0.0,
                    "data_gen_sec": gen_sec,
                    "notes": str(exc),
                }
            )

    # Batch size comparison at 10,000 records
    batch_results = []
    sample_10k = generate_synthetic_ticks(
        symbols=DEFAULT_SYMBOLS,
        num_ticks=10_000,
        seed=999,
        source_label="benchmark_batch_compare",
        trade_id_prefix="BC",
    )
    for b_size in batch_compare:
        tm.delete_table_if_exists(BENCHMARK_TABLE)
        tm.ensure_table(BENCHMARK_TABLE)
        stats = ingest_dataframe_to_hbase(
            sample_10k,
            client=client,
            config=cfg,
            table_name=BENCHMARK_TABLE,
            batch_size=b_size,
            clean_first=False,
            record_history=False,
            run_label=f"batch_compare_{b_size}",
        )
        batch_results.append(
            {
                "records": 10_000,
                "batch_size": b_size,
                "duration_sec": stats["duration_sec"],
                "throughput_rps": stats["throughput_rps"],
                "succeeded": stats["succeeded"],
                "failed": stats["failed"],
            }
        )

    if cleanup_table:
        tm.delete_table_if_exists(BENCHMARK_TABLE)

    payload = {
        "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "hbase_mode": cfg.mode,
        "host": cfg.host,
        "thrift_port": cfg.thrift_port,
        "scale_benchmarks": scale_results,
        "batch_size_comparison": batch_results,
    }

    BENCHMARKS_DIR.mkdir(parents=True, exist_ok=True)
    json_path = BENCHMARKS_DIR / "ingestion_benchmark_results.json"
    csv_path = BENCHMARKS_DIR / "ingestion_benchmark_results.csv"

    json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    pd.DataFrame(scale_results).to_csv(csv_path, index=False)
    pd.DataFrame(batch_results).to_csv(
        BENCHMARKS_DIR / "batch_size_comparison.csv", index=False
    )

    logger.info("Saved ingestion benchmark results to %s", json_path)
    return payload


def main():
    parser = argparse.ArgumentParser(description="Run real HBase ingestion benchmarks.")
    parser.add_argument(
        "--sizes",
        nargs="+",
        type=int,
        default=[10_000, 100_000, 500_000, 1_000_000],
        help="Record counts to benchmark.",
    )
    parser.add_argument(
        "--keep-table",
        action="store_true",
        help="Keep benchmark table populated after run.",
    )
    args = parser.parse_args()
    result = run_ingestion_benchmark(sizes=args.sizes, cleanup_table=not args.keep_table)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
