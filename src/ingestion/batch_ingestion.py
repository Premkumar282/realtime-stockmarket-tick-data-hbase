"""
High-throughput batch ingestion into Apache HBase.

Why batch writes?
Sending one HBase Put per network RPC adds round-trip latency for every tick.
Using HappyBase's `table.batch(batch_size=500)` groups hundreds of Puts into
a single Thrift call, increasing write throughput dramatically.
"""

from datetime import datetime, timezone
import json
from pathlib import Path
import time
from typing import Dict, List, Optional
import pandas as pd

from config.hbase_config import HBaseConfig, get_hbase_config
from config.settings import RESULTS_DIR
from src.data.data_cleaner import clean_tick_dataframe
from src.database.hbase_client import HBaseClient
from src.database.row_key import build_row_key
from src.database.table_manager import TableManager
from src.utils.logger import get_logger
from src.utils.validators import validate_tick_record

logger = get_logger(__name__)

INGESTION_HISTORY_PATH: Path = RESULTS_DIR / "ingestion_history.json"


def _tick_to_hbase_columns(tick: dict, ingested_at_iso: str) -> Dict[bytes, bytes]:
    """
    Map a validated tick dictionary to HBase column qualifiers across `info` and `meta`.

    Separating `info` (core price/volume/time data) from `meta` (source/exchange/audit)
    allows HBase to read only the `info` family during fast price analytics.
    """
    return {
        b"info:symbol": str(tick["symbol"]).encode("utf-8"),
        b"info:trade_id": str(tick["trade_id"]).encode("utf-8"),
        b"info:timestamp_ms": str(int(tick["timestamp_ms"])).encode("utf-8"),
        b"info:price": f"{float(tick['price']):.4f}".encode("utf-8"),
        b"info:volume": str(int(tick["volume"])).encode("utf-8"),
        b"meta:exchange": str(tick.get("exchange", "NASDAQ")).encode("utf-8"),
        b"meta:source": str(tick.get("source", "unknown")).encode("utf-8"),
        b"meta:is_synthetic": ("true" if tick.get("is_synthetic", False) else "false").encode("utf-8"),
        b"meta:record_type": str(tick.get("record_type", "trade_tick")).encode("utf-8"),
        b"meta:ingested_at": ingested_at_iso.encode("utf-8"),
    }


def record_ingestion_stats(stats: dict, history_path: Path = INGESTION_HISTORY_PATH) -> None:
    """Append an ingestion run summary to `results/ingestion_history.json`."""
    history_path.parent.mkdir(parents=True, exist_ok=True)
    history: List[dict] = []
    if history_path.exists():
        try:
            history = json.loads(history_path.read_text(encoding="utf-8"))
            if not isinstance(history, list):
                history = []
        except Exception:
            history = []

    history.append(stats)
    # Keep the latest 100 ingestion runs so the file stays lightweight
    history = history[-100:]
    history_path.write_text(json.dumps(history, indent=2), encoding="utf-8")


def load_ingestion_history(history_path: Path = INGESTION_HISTORY_PATH) -> List[dict]:
    """Read past ingestion run metrics from disk (empty list if none yet)."""
    if not history_path.exists():
        return []
    try:
        data = json.loads(history_path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def ingest_dataframe_to_hbase(
    df: pd.DataFrame,
    client: Optional[HBaseClient] = None,
    config: Optional[HBaseConfig] = None,
    table_name: Optional[str] = None,
    batch_size: Optional[int] = None,
    clean_first: bool = True,
    record_history: bool = True,
    run_label: str = "batch_ingestion",
) -> dict:
    """
    Clean, validate, and write a DataFrame of stock ticks into HBase in batches.

    This operation is incremental and restart-safe:
    - Existing rows in `stock_ticks` are never deleted.
    - Deterministic row keys (`symbol#reverse_ts#trade_id`) make re-ingesting the
      same trade idempotent.
    """
    cfg = config or get_hbase_config()
    hbase_client = client or HBaseClient(cfg)
    target_table = table_name or cfg.table_name
    effective_batch_size = max(1, int(batch_size or cfg.batch_size))

    TableManager(hbase_client, cfg).ensure_table(target_table)

    clean_stats = {
        "input_rows": len(df) if df is not None else 0,
        "dropped_invalid": 0,
        "dropped_duplicates": 0,
        "output_rows": len(df) if df is not None else 0,
    }
    if clean_first:
        working_df, clean_stats = clean_tick_dataframe(df)
    else:
        working_df = df.copy() if df is not None else pd.DataFrame()

    processed = 0
    succeeded = 0
    failed = clean_stats["dropped_invalid"]
    errors: List[str] = []

    ingested_at_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    start_time = time.perf_counter()

    if not working_df.empty:
        records = working_df.to_dict(orient="records")
        with hbase_client.connection() as conn:
            table = conn.table(target_table)
            # Process in explicit chunks so any failed chunk is isolated and counted
            for offset in range(0, len(records), effective_batch_size):
                chunk = records[offset : offset + effective_batch_size]
                valid_items = []
                for rec in chunk:
                    processed += 1
                    ok, err_msg = validate_tick_record(rec)
                    if not ok:
                        failed += 1
                        if len(errors) < 20:
                            errors.append(f"Row {processed}: {err_msg}")
                        continue
                    rk = build_row_key(rec["symbol"], int(rec["timestamp_ms"]), str(rec["trade_id"]))
                    cols = _tick_to_hbase_columns(rec, ingested_at_iso)
                    valid_items.append((rk, cols))

                if not valid_items:
                    continue

                try:
                    with table.batch(batch_size=effective_batch_size) as batch:
                        for rk, cols in valid_items:
                            batch.put(rk, cols)
                    succeeded += len(valid_items)
                except Exception as exc:
                    failed += len(valid_items)
                    err_text = f"Batch write error at offset {offset}: {exc}"
                    logger.error(err_text)
                    if len(errors) < 20:
                        errors.append(err_text)

    duration_sec = max(1e-6, time.perf_counter() - start_time)
    throughput_rps = succeeded / duration_sec if succeeded > 0 else 0.0

    summary = {
        "run_label": run_label,
        "timestamp": ingested_at_iso,
        "table_name": target_table,
        "input_rows": clean_stats["input_rows"],
        "dropped_invalid": clean_stats["dropped_invalid"],
        "dropped_duplicates": clean_stats["dropped_duplicates"],
        "processed": processed,
        "succeeded": succeeded,
        "failed": failed,
        "batch_size": effective_batch_size,
        "duration_sec": round(duration_sec, 4),
        "throughput_rps": round(throughput_rps, 2),
        "errors": errors,
    }

    if record_history:
        record_ingestion_stats(summary)

    logger.info(
        "Ingestion '%s' complete: %d succeeded, %d failed in %.3fs (%.1f rec/s)",
        run_label,
        succeeded,
        failed,
        duration_sec,
        throughput_rps,
    )
    return summary
