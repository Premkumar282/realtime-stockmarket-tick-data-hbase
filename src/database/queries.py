"""
Reusable Apache HBase query and data retrieval module.

All queries read directly from the `stock_ticks` table in HBase using
HappyBase scans, row-key prefixes, and row-start / row-stop range bounds.
No CSV files or fake in-memory databases are used as the query source.
"""

import time
from typing import Dict, List, Optional, Tuple
import pandas as pd

from config.hbase_config import HBaseConfig, get_hbase_config
from src.database.hbase_client import HBaseClient
from src.database.row_key import build_symbol_prefix, build_time_range_bounds, parse_row_key
from src.utils.logger import get_logger
from src.utils.validators import format_timestamp_iso, normalize_symbol

logger = get_logger(__name__)


def _decode_row(row_key: bytes, data: Dict[bytes, bytes]) -> dict:
    """
    Convert a raw HBase row `(row_key, {family:qualifier -> bytes})` into a clean Python dict.
    """
    parsed_key = parse_row_key(row_key)

    def _get_str(col: bytes, default: str = "") -> str:
        val = data.get(col)
        return val.decode("utf-8", errors="replace") if val is not None else default

    def _get_float(col: bytes, default: float = 0.0) -> float:
        raw = _get_str(col)
        try:
            return float(raw)
        except ValueError:
            return default

    def _get_int(col: bytes, default: int = 0) -> int:
        raw = _get_str(col)
        try:
            return int(float(raw))
        except ValueError:
            return default

    ts_ms = _get_int(b"info:timestamp_ms", int(parsed_key["timestamp_ms"]))
    is_syn_raw = _get_str(b"meta:is_synthetic", "false").lower()

    return {
        "row_key": row_key.decode("utf-8", errors="replace"),
        "symbol": _get_str(b"info:symbol", str(parsed_key["symbol"])),
        "trade_id": _get_str(b"info:trade_id", str(parsed_key["trade_id"])),
        "timestamp_ms": ts_ms,
        "timestamp": pd.to_datetime(ts_ms, unit="ms", utc=True),
        "timestamp_str": format_timestamp_iso(ts_ms),
        "price": _get_float(b"info:price"),
        "volume": _get_int(b"info:volume"),
        "exchange": _get_str(b"meta:exchange", "NASDAQ"),
        "source": _get_str(b"meta:source", "unknown"),
        "is_synthetic": is_syn_raw in ("true", "1", "yes"),
        "record_type": _get_str(b"meta:record_type", "trade_tick"),
        "ingested_at": _get_str(b"meta:ingested_at", ""),
    }


def _apply_numeric_filters(
    records: List[dict],
    min_price: Optional[float] = None,
    max_price: Optional[float] = None,
    min_volume: Optional[int] = None,
    max_volume: Optional[int] = None,
) -> List[dict]:
    """Filter decoded tick records by optional price and volume bounds."""
    filtered = []
    for rec in records:
        price = rec["price"]
        volume = rec["volume"]
        if min_price is not None and price < min_price:
            continue
        if max_price is not None and price > max_price:
            continue
        if min_volume is not None and volume < min_volume:
            continue
        if max_volume is not None and volume > max_volume:
            continue
        filtered.append(rec)
    return filtered


class StockTickQueryService:
    """Provides low-latency time-series and filtered queries over HBase `stock_ticks`."""

    def __init__(self, client: Optional[HBaseClient] = None, config: Optional[HBaseConfig] = None):
        self.config = config or get_hbase_config()
        self.client = client or HBaseClient(self.config)

    def _scan_to_records(
        self,
        row_prefix: Optional[bytes] = None,
        row_start: Optional[bytes] = None,
        row_stop: Optional[bytes] = None,
        limit: Optional[int] = None,
        batch_size: int = 1000,
    ) -> List[dict]:
        """Execute an HBase scan and return decoded tick dictionaries."""
        rows: List[dict] = []
        with self.client.connection() as conn:
            table = conn.table(self.config.table_name)
            scan_kwargs = {"batch_size": batch_size}
            if row_prefix is not None:
                scan_kwargs["row_prefix"] = row_prefix
            if row_start is not None:
                scan_kwargs["row_start"] = row_start
            if row_stop is not None:
                scan_kwargs["row_stop"] = row_stop
            if limit is not None and limit > 0:
                scan_kwargs["limit"] = limit

            for rk, data in table.scan(**scan_kwargs):
                rows.append(_decode_row(rk, data))
        return rows

    def get_latest_tick(self, symbol: str) -> Tuple[Optional[dict], float]:
        """
        Retrieve the single most recent tick for a stock symbol.

        Because our row key uses a reverse timestamp (`symbol#reverse_ts#trade_id`),
        the newest record is always the FIRST key under the `<symbol>#` prefix!
        """
        start_time = time.perf_counter()
        prefix = build_symbol_prefix(symbol)
        rows = self._scan_to_records(row_prefix=prefix, limit=1, batch_size=1)
        latency_ms = (time.perf_counter() - start_time) * 1000.0
        return (rows[0] if rows else None), round(latency_ms, 2)

    def get_latest_n_ticks(self, symbol: str, n: int = 100) -> Tuple[pd.DataFrame, float]:
        """Retrieve the latest `n` ticks for a stock symbol ordered newest-first."""
        start_time = time.perf_counter()
        prefix = build_symbol_prefix(symbol)
        rows = self._scan_to_records(row_prefix=prefix, limit=max(1, int(n)), batch_size=min(1000, max(10, int(n))))
        latency_ms = (time.perf_counter() - start_time) * 1000.0
        return pd.DataFrame(rows), round(latency_ms, 2)

    def get_ticks_by_time_range(
        self,
        symbol: str,
        start_ms: int,
        end_ms: int,
        limit: Optional[int] = None,
    ) -> Tuple[pd.DataFrame, float]:
        """
        Retrieve ticks for one stock within `[start_ms, end_ms]` using HBase
        `row_start` and `row_stop` bounds (avoiding a full-table scan).
        """
        start_time = time.perf_counter()
        row_start, row_stop = build_time_range_bounds(symbol, start_ms, end_ms)
        rows = self._scan_to_records(row_start=row_start, row_stop=row_stop, limit=limit)
        latency_ms = (time.perf_counter() - start_time) * 1000.0
        return pd.DataFrame(rows), round(latency_ms, 2)

    def query_ticks(
        self,
        symbols: Optional[List[str]] = None,
        start_ms: Optional[int] = None,
        end_ms: Optional[int] = None,
        min_price: Optional[float] = None,
        max_price: Optional[float] = None,
        min_volume: Optional[int] = None,
        max_volume: Optional[int] = None,
        limit: int = 500,
    ) -> Tuple[pd.DataFrame, float]:
        """
        Flexible multi-symbol, time-range, and price/volume filtered query against HBase.

        Strategy:
        - If specific symbols are provided, scan each symbol's prefix or time range
          individually instead of scanning the entire table.
        - If no symbols are specified, scan the table up to a bounded window.
        """
        start_time = time.perf_counter()
        has_numeric_filters = any(
            v is not None for v in (min_price, max_price, min_volume, max_volume)
        )
        # Fetch extra rows when post-filtering numerically so `limit` can still be met
        scan_limit = None if has_numeric_filters else max(1, int(limit))
        collected: List[dict] = []

        if symbols:
            clean_symbols = [normalize_symbol(s) for s in symbols if str(s).strip()]
            for sym in clean_symbols:
                if start_ms is not None and end_ms is not None:
                    row_start, row_stop = build_time_range_bounds(sym, start_ms, end_ms)
                    sym_rows = self._scan_to_records(
                        row_start=row_start, row_stop=row_stop, limit=scan_limit
                    )
                else:
                    sym_rows = self._scan_to_records(
                        row_prefix=build_symbol_prefix(sym), limit=scan_limit
                    )

                if has_numeric_filters:
                    sym_rows = _apply_numeric_filters(
                        sym_rows, min_price=min_price, max_price=max_price,
                        min_volume=min_volume, max_volume=max_volume,
                    )
                collected.extend(sym_rows)
        else:
            # All symbols scan
            raw_rows = self._scan_to_records(limit=None if has_numeric_filters else max(1, int(limit)))
            if start_ms is not None:
                raw_rows = [r for r in raw_rows if r["timestamp_ms"] >= start_ms]
            if end_ms is not None:
                raw_rows = [r for r in raw_rows if r["timestamp_ms"] <= end_ms]
            if has_numeric_filters:
                raw_rows = _apply_numeric_filters(
                    raw_rows, min_price=min_price, max_price=max_price,
                    min_volume=min_volume, max_volume=max_volume,
                )
            collected = raw_rows

        # Sort newest first overall, then enforce limit
        collected.sort(key=lambda r: (r["timestamp_ms"], r["trade_id"]), reverse=True)
        if limit is not None and limit > 0:
            collected = collected[: int(limit)]

        latency_ms = (time.perf_counter() - start_time) * 1000.0
        return pd.DataFrame(collected), round(latency_ms, 2)

    def count_ticks(self, symbol: Optional[str] = None, max_scan: Optional[int] = None) -> Tuple[int, float]:
        """
        Count stored ticks (overall or for one symbol) using key-only / minimal-column scan.
        Scanning a single column (`info:symbol`) minimizes network payload over Thrift.
        """
        start_time = time.perf_counter()
        count = 0
        with self.client.connection() as conn:
            table = conn.table(self.config.table_name)
            scan_kwargs = {"columns": [b"info:symbol"], "batch_size": 2000}
            if symbol:
                scan_kwargs["row_prefix"] = build_symbol_prefix(symbol)
            if max_scan is not None and max_scan > 0:
                scan_kwargs["limit"] = max_scan
            for _ in table.scan(**scan_kwargs):
                count += 1
        latency_ms = (time.perf_counter() - start_time) * 1000.0
        return count, round(latency_ms, 2)

    def get_symbol_summaries(self, symbols: List[str]) -> Tuple[List[dict], float]:
        """
        Retrieve fast per-symbol summary (latest tick + count) for the Market Overview.
        """
        start_time = time.perf_counter()
        summaries: List[dict] = []
        for sym in symbols:
            latest, _ = self.get_latest_tick(sym)
            cnt, _ = self.count_ticks(sym)
            if latest is not None:
                summaries.append(
                    {
                        "symbol": sym,
                        "latest_price": latest["price"],
                        "latest_volume": latest["volume"],
                        "latest_timestamp": latest["timestamp_str"],
                        "latest_timestamp_ms": latest["timestamp_ms"],
                        "exchange": latest["exchange"],
                        "source": latest["source"],
                        "tick_count": cnt,
                    }
                )
        latency_ms = (time.perf_counter() - start_time) * 1000.0
        return summaries, round(latency_ms, 2)

    def get_available_symbols(self, candidate_symbols: List[str]) -> Tuple[List[str], float]:
        """Check which symbols from `candidate_symbols` currently have data in HBase."""
        start_time = time.perf_counter()
        present: List[str] = []
        with self.client.connection() as conn:
            table = conn.table(self.config.table_name)
            for sym in candidate_symbols:
                prefix = build_symbol_prefix(sym)
                for _ in table.scan(row_prefix=prefix, limit=1, columns=[b"info:symbol"]):
                    present.append(sym)
                    break
        latency_ms = (time.perf_counter() - start_time) * 1000.0
        return present, round(latency_ms, 2)
