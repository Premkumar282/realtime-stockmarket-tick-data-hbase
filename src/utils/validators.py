"""
Validation helpers for stock tick data, timestamps, and query filters.

Keeping validation functions separate makes data cleaning, ingestion,
and query handling easy to read and unit-test.
"""

from datetime import datetime, timezone
from typing import Any, Optional, Tuple


def normalize_symbol(symbol: Any) -> str:
    """
    Normalize a stock ticker symbol to uppercase without surrounding spaces.

    Raises:
        ValueError: If the symbol is empty or invalid.
    """
    if symbol is None:
        raise ValueError("Stock symbol cannot be None.")
    cleaned = str(symbol).strip().upper()
    if not cleaned or len(cleaned) > 16:
        raise ValueError(f"Invalid stock symbol: {symbol!r}")
    # Prevent delimiter collisions with '#' used in HBase row keys
    if "#" in cleaned:
        raise ValueError(f"Stock symbol cannot contain '#': {cleaned!r}")
    return cleaned


def parse_timestamp_ms(value: Any) -> int:
    """
    Convert a timestamp (int milliseconds, int/float seconds, ISO string, or datetime)
    into UTC epoch milliseconds (13-digit integer).

    Why milliseconds?
    Stock tick data often has multiple trades inside the same second.
    Millisecond precision preserves trade ordering without losing granularity.
    """
    if value is None:
        raise ValueError("Timestamp cannot be None.")

    if isinstance(value, datetime):
        dt = value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
        return int(dt.timestamp() * 1000)

    if isinstance(value, (int, float)):
        numeric = float(value)
        if numeric <= 0:
            raise ValueError(f"Timestamp must be positive: {value!r}")
        # Heuristic: values >= 1e12 are already in milliseconds; smaller values are seconds
        if numeric >= 1_000_000_000_000:
            return int(numeric)
        return int(numeric * 1000)

    text = str(value).strip()
    if not text:
        raise ValueError("Timestamp string cannot be empty.")

    # Check if string is numeric
    try:
        numeric = float(text)
        return parse_timestamp_ms(numeric)
    except ValueError:
        pass

    # Handle ISO 8601 strings (including trailing 'Z')
    iso_text = text.replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(iso_text)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return int(dt.timestamp() * 1000)
    except ValueError:
        pass

    # Fallback common date-time formats
    for fmt in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            dt = datetime.strptime(text, fmt).replace(tzinfo=timezone.utc)
            return int(dt.timestamp() * 1000)
        except ValueError:
            continue

    raise ValueError(f"Unrecognized timestamp format: {value!r}")


def format_timestamp_iso(timestamp_ms: int) -> str:
    """Convert epoch milliseconds into a readable UTC ISO-8601 string."""
    dt = datetime.fromtimestamp(timestamp_ms / 1000.0, tz=timezone.utc)
    return dt.strftime("%Y-%m-%d %H:%M:%S.%f")[:-3] + " UTC"


def validate_tick_record(tick: dict) -> Tuple[bool, Optional[str]]:
    """
    Validate a single stock tick dictionary before writing to HBase.

    Returns:
        (True, None) if valid, otherwise (False, error_message).
    """
    required_fields = ("symbol", "trade_id", "timestamp_ms", "price", "volume")
    for field in required_fields:
        if field not in tick or tick[field] is None:
            return False, f"Missing required field '{field}'"

    try:
        normalize_symbol(tick["symbol"])
    except ValueError as exc:
        return False, str(exc)

    trade_id = str(tick["trade_id"]).strip()
    if not trade_id or "#" in trade_id:
        return False, f"Invalid trade_id: {tick['trade_id']!r}"

    try:
        ts_ms = int(tick["timestamp_ms"])
        if ts_ms <= 0:
            return False, f"timestamp_ms must be positive, got {ts_ms}"
    except (TypeError, ValueError):
        return False, f"Invalid timestamp_ms: {tick['timestamp_ms']!r}"

    try:
        price = float(tick["price"])
        if price <= 0:
            return False, f"Price must be > 0, got {price}"
    except (TypeError, ValueError):
        return False, f"Invalid price: {tick['price']!r}"

    try:
        volume = int(tick["volume"])
        if volume <= 0:
            return False, f"Volume must be > 0, got {volume}"
    except (TypeError, ValueError):
        return False, f"Invalid volume: {tick['volume']!r}"

    return True, None
