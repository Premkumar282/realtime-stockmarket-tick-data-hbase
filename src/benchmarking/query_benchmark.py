"""
Reproducible HBase query latency benchmarking.

Measures average and p95 latency (milliseconds) across key query patterns:
1. Latest single tick for a symbol (reverse-timestamp prefix scan, limit=1)
2. Latest 100 ticks for a symbol
3. Timestamp-range scan (`row_start` / `row_stop`)
4. Price & volume filtered scan
5. Multi-symbol query
"""

import argparse
from datetime import datetime, timezone
import json
from typing import List, Optional
import numpy as np
import pandas as pd

from config.hbase_config import get_hbase_config
from config.settings import BENCHMARKS_DIR, DEFAULT_SYMBOLS
from src.data.data_generator import generate_synthetic_ticks
from src.database.hbase_client import HBaseClient
from src.database.queries import StockTickQueryService
from src.database.table_manager import TableManager
from src.ingestion.batch_ingestion import ingest_dataframe_to_hbase
from src.utils.logger import get_logger

logger = get_logger(__name__)


def _summarize_latencies(query_name: str, latencies_ms: List[float], rows_returned: int) -> dict:
    """Compute min, average, median, p95, and max latency from repeated runs."""
    arr = np.array(latencies_ms, dtype=float)
    return {
        "query_type": query_name,
        "iterations": int(len(arr)),
        "rows_returned": int(rows_returned),
        "avg_latency_ms": round(float(np.mean(arr)), 2),
        "p50_latency_ms": round(float(np.percentile(arr, 50)), 2),
        "p95_latency_ms": round(float(np.percentile(arr, 95)), 2),
        "min_latency_ms": round(float(np.min(arr)), 2),
        "max_latency_ms": round(float(np.max(arr)), 2),
    }


def run_query_benchmark(
    iterations: int = 10,
    table_name: Optional[str] = None,
    seed_if_empty: int = 10_000,
) -> dict:
    """
    Benchmark query latency on actual HBase data and save results under `results/benchmarks/`.
    """
    cfg = get_hbase_config()
    target_table = table_name or cfg.table_name
    bench_cfg = cfg if target_table == cfg.table_name else type(cfg)(
        **{**cfg.__dict__, "table_name": target_table}
    )

    client = HBaseClient(bench_cfg)
    status = client.check_connection()
    if not status["connected"]:
        raise RuntimeError(f"Cannot run HBase query benchmark: {status['error']}")

    tm = TableManager(client, bench_cfg)
    tm.ensure_table(target_table)
    qs = StockTickQueryService(client, bench_cfg)

    total_rows, _ = qs.count_ticks(max_scan=seed_if_empty)
    if total_rows == 0:
        logger.info("Table '%s' is empty; seeding %d synthetic ticks for query benchmark...", target_table, seed_if_empty)
        df_seed = generate_synthetic_ticks(
            symbols=DEFAULT_SYMBOLS,
            num_ticks=seed_if_empty,
            seed=777,
            source_label="query_benchmark_seed",
            trade_id_prefix="QBM",
        )
        ingest_dataframe_to_hbase(
            df_seed,
            client=client,
            config=bench_cfg,
            table_name=target_table,
            batch_size=1000,
            clean_first=False,
            record_history=False,
            run_label="query_benchmark_seed",
        )
        total_rows, _ = qs.count_ticks()

    # Determine a valid time window from actual stored AAPL ticks
    sample_df, _ = qs.get_latest_n_ticks("AAPL", n=200)
    if sample_df.empty:
        # Pick whichever default symbol exists
        avail, _ = qs.get_available_symbols(DEFAULT_SYMBOLS)
        test_sym = avail[0] if avail else "AAPL"
        sample_df, _ = qs.get_latest_n_ticks(test_sym, n=200)
    else:
        test_sym = "AAPL"

    if not sample_df.empty:
        end_ms = int(sample_df["timestamp_ms"].max())
        start_ms = int(sample_df["timestamp_ms"].min())
        mid_price = float(sample_df["price"].median())
    else:
        end_ms = 1_800_000_000_000
        start_ms = 1_700_000_000_000
        mid_price = 100.0

    benchmarks = []

    # 1. Latest single tick (O(1) reverse-timestamp prefix lookup)
    lats = []
    rows_cnt = 0
    for _ in range(iterations):
        rec, ms = qs.get_latest_tick(test_sym)
        lats.append(ms)
        rows_cnt = 1 if rec else 0
    benchmarks.append(_summarize_latencies(f"Latest 1 Tick ({test_sym})", lats, rows_cnt))

    # 2. Latest 100 ticks
    lats = []
    for _ in range(iterations):
        df_res, ms = qs.get_latest_n_ticks(test_sym, n=100)
        lats.append(ms)
        rows_cnt = len(df_res)
    benchmarks.append(_summarize_latencies(f"Latest 100 Ticks ({test_sym})", lats, rows_cnt))

    # 3. Timestamp-range scan
    lats = []
    for _ in range(iterations):
        df_res, ms = qs.get_ticks_by_time_range(test_sym, start_ms=start_ms, end_ms=end_ms, limit=200)
        lats.append(ms)
        rows_cnt = len(df_res)
    benchmarks.append(_summarize_latencies(f"Time-Range Scan ({test_sym})", lats, rows_cnt))

    # 4. Price + volume filtered query
    lats = []
    for _ in range(iterations):
        df_res, ms = qs.query_ticks(
            symbols=[test_sym],
            min_price=mid_price,
            min_volume=20,
            limit=200,
        )
        lats.append(ms)
        rows_cnt = len(df_res)
    benchmarks.append(_summarize_latencies(f"Price & Volume Filter ({test_sym})", lats, rows_cnt))

    # 5. Multi-symbol query (3 stocks)
    multi_syms = DEFAULT_SYMBOLS[:3]
    lats = []
    for _ in range(iterations):
        df_res, ms = qs.query_ticks(symbols=multi_syms, limit=300)
        lats.append(ms)
        rows_cnt = len(df_res)
    benchmarks.append(_summarize_latencies("Multi-Symbol Query (3 Stocks)", lats, rows_cnt))

    payload = {
        "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "table_name": target_table,
        "approx_rows_in_table": total_rows,
        "iterations_per_query": iterations,
        "hbase_mode": bench_cfg.mode,
        "query_benchmarks": benchmarks,
    }

    BENCHMARKS_DIR.mkdir(parents=True, exist_ok=True)
    json_path = BENCHMARKS_DIR / "query_benchmark_results.json"
    csv_path = BENCHMARKS_DIR / "query_benchmark_results.csv"

    json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    pd.DataFrame(benchmarks).to_csv(csv_path, index=False)

    logger.info("Saved query benchmark results to %s", json_path)
    return payload


def main():
    parser = argparse.ArgumentParser(description="Run real HBase query latency benchmarks.")
    parser.add_argument("--iterations", type=int, default=10, help="Runs per query type.")
    parser.add_argument("--table", type=str, default=None, help="Target HBase table.")
    args = parser.parse_args()
    result = run_query_benchmark(iterations=args.iterations, table_name=args.table)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
