"""
Row-key generation, parsing, and scan-range helpers for HBase time-series storage.

Row-key format:
    <SYMBOL>#<REVERSE_TIMESTAMP_MS>#<TRADE_ID>

Example:
    AAPL#8202495456699#AAPL-00000042

Why this design?
1. HBase stores all rows sorted lexicographically by row key.
2. Prefixing with <SYMBOL> groups all ticks for one stock together on disk, so
   single-stock queries only scan that stock's contiguous key range.
3. Reversing the 13-digit UTC millisecond timestamp (MAX_TIMESTAMP_MS - ts)
   puts the NEWEST trades at the TOP (smallest lexicographical key).
   Fetching the latest tick or latest N ticks only reads the first N rows!
4. Appending #<TRADE_ID> guarantees uniqueness even when multiple trades
   happen within the exact same millisecond.
"""

from typing import Dict, Tuple

from src.utils.validators import normalize_symbol

# 13 nines = year 2286 in epoch milliseconds, ensuring fixed-width 13-digit keys.
MAX_TIMESTAMP_MS: int = 9_999_999_999_999
DELIMITER: str = "#"


def make_reverse_timestamp(timestamp_ms: int) -> str:
    """
    Convert UTC epoch milliseconds into a fixed-width 13-digit reverse timestamp.

    Larger (newer) timestamps produce smaller strings, so HBase sorts newer
    ticks first when scanning a symbol prefix.
    """
    if timestamp_ms < 0 or timestamp_ms > MAX_TIMESTAMP_MS:
        raise ValueError(
            f"timestamp_ms must be between 0 and {MAX_TIMESTAMP_MS}, got {timestamp_ms}"
        )
    reversed_value = MAX_TIMESTAMP_MS - int(timestamp_ms)
    return f"{reversed_value:013d}"


def decode_reverse_timestamp(reverse_ts: str) -> int:
    """Convert a 13-digit reverse timestamp string back to UTC epoch milliseconds."""
    return MAX_TIMESTAMP_MS - int(reverse_ts)


def build_row_key(symbol: str, timestamp_ms: int, trade_id: str) -> bytes:
    """
    Build the HBase row key bytes: `<SYMBOL>#<REVERSE_TS>#<TRADE_ID>`.

    Consistent encoding here ensures ingestion and queries align exactly.
    """
    clean_symbol = normalize_symbol(symbol)
    clean_trade_id = str(trade_id).strip()
    if not clean_trade_id or DELIMITER in clean_trade_id:
        raise ValueError(f"Invalid trade_id for row key: {trade_id!r}")

    rev_ts = make_reverse_timestamp(int(timestamp_ms))
    key_str = f"{clean_symbol}{DELIMITER}{rev_ts}{DELIMITER}{clean_trade_id}"
    return key_str.encode("utf-8")


def parse_row_key(row_key: bytes) -> Dict[str, object]:
    """
    Decode an HBase row key back into symbol, timestamp_ms, reverse_ts, and trade_id.
    """
    text = row_key.decode("utf-8") if isinstance(row_key, (bytes, bytearray)) else str(row_key)
    parts = text.split(DELIMITER, 2)
    if len(parts) != 3:
        raise ValueError(f"Malformed row key: {text!r}")

    symbol, rev_ts, trade_id = parts
    return {
        "symbol": symbol,
        "reverse_timestamp": rev_ts,
        "timestamp_ms": decode_reverse_timestamp(rev_ts),
        "trade_id": trade_id,
    }


def build_symbol_prefix(symbol: str) -> bytes:
    """Return the HBase row-key prefix `<SYMBOL>#` for scanning all ticks of one stock."""
    return f"{normalize_symbol(symbol)}{DELIMITER}".encode("utf-8")


def build_time_range_bounds(
    symbol: str,
    start_ms: int,
    end_ms: int,
) -> Tuple[bytes, bytes]:
    """
    Compute (row_start, row_stop) bytes for scanning `[start_ms, end_ms]` inclusive.

    Because timestamps are reversed:
    - The NEWER bound (`end_ms`) has the SMALLER reverse timestamp -> `row_start`.
    - The OLDER bound (`start_ms`) has the LARGER reverse timestamp -> `row_stop`.

    In HBase, `row_start` is inclusive and `row_stop` is exclusive.
    Using `make_reverse_timestamp(start_ms - 1)` as `row_stop` guarantees every
    trade at `timestamp_ms == start_ms` (regardless of trade_id) is included,
    while any trade at `start_ms - 1` or earlier is excluded.
    """
    clean_symbol = normalize_symbol(symbol)
    start_val = int(start_ms)
    end_val = int(end_ms)
    if start_val > end_val:
        raise ValueError(f"start_ms ({start_val}) cannot be greater than end_ms ({end_val})")

    row_start = f"{clean_symbol}{DELIMITER}{make_reverse_timestamp(end_val)}{DELIMITER}".encode(
        "utf-8"
    )
    if start_val > 0:
        row_stop = f"{clean_symbol}{DELIMITER}{make_reverse_timestamp(start_val - 1)}".encode(
            "utf-8"
        )
    else:
        # Include timestamp 0 while stopping before the next symbol
        row_stop = f"{clean_symbol}{DELIMITER}\xff".encode("utf-8")

    return row_start, row_stop
