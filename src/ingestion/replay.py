"""
Controlled historical replay and incremental streaming ingestion into Apache HBase.

This module replays ticks in small time-ordered chunks so the user can watch
data arrive incrementally in the dashboard or CLI without deleting existing rows
or blocking the Streamlit interface.
"""

import time
from typing import Dict, Iterator, List, Optional
import pandas as pd

from config.hbase_config import HBaseConfig
from src.data.data_generator import generate_live_tick_batch
from src.database.hbase_client import HBaseClient
from src.ingestion.batch_ingestion import ingest_dataframe_to_hbase
from src.utils.logger import get_logger

logger = get_logger(__name__)


def replay_dataframe_chunks(
    df: pd.DataFrame,
    chunk_size: int = 50,
    delay_sec: float = 0.0,
    client: Optional[HBaseClient] = None,
    config: Optional[HBaseConfig] = None,
) -> Iterator[dict]:
    """
    Yield per-chunk ingestion stats while replaying a DataFrame chronologically into HBase.

    Using a generator lets both CLI scripts and Streamlit loops update progress
    incrementally after each small chunk instead of blocking until the entire job ends.
    """
    if df is None or df.empty:
        return

    ordered = df.sort_values("timestamp_ms", ascending=True).reset_index(drop=True)
    step = max(1, int(chunk_size))

    for start in range(0, len(ordered), step):
        chunk_df = ordered.iloc[start : start + step].copy()
        stats = ingest_dataframe_to_hbase(
            chunk_df,
            client=client,
            config=config,
            batch_size=step,
            clean_first=True,
            record_history=True,
            run_label="historical_replay_chunk",
        )
        stats["chunk_start"] = start
        stats["chunk_end"] = min(len(ordered), start + step)
        stats["total_replay_rows"] = len(ordered)
        yield stats

        if delay_sec > 0 and (start + step) < len(ordered):
            time.sleep(delay_sec)


def ingest_synthetic_live_step(
    symbols: Optional[List[str]] = None,
    last_prices: Optional[Dict[str, float]] = None,
    ticks_per_batch: int = 12,
    client: Optional[HBaseClient] = None,
    config: Optional[HBaseConfig] = None,
) -> dict:
    """
    Generate and immediately ingest one small batch of synthetic real-time ticks.
    Returns both the ingestion summary and the latest prices per symbol.
    """
    batch_df = generate_live_tick_batch(
        symbols=symbols,
        last_prices=last_prices,
        ticks_per_batch=ticks_per_batch,
    )
    stats = ingest_dataframe_to_hbase(
        batch_df,
        client=client,
        config=config,
        batch_size=max(10, ticks_per_batch),
        clean_first=True,
        record_history=True,
        run_label="synthetic_live_tick_batch",
    )

    updated_prices = dict(last_prices or {})
    if not batch_df.empty:
        latest_per_sym = batch_df.sort_values("timestamp_ms").groupby("symbol").last()
        for sym, row in latest_per_sym.iterrows():
            updated_prices[str(sym)] = float(row["price"])
    stats["latest_prices"] = updated_prices
    return stats
