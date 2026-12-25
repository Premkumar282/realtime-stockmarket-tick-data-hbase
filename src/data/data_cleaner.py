"""
Data cleaning and normalization for stock tick DataFrames.

Before writing ticks into Apache HBase, raw records are cleaned to ensure:
- Symbols are uppercase and non-empty.
- Timestamps are normalized to 13-digit UTC epoch milliseconds.
- Prices and volumes are valid positive numbers (no NaNs, zeros, or negatives).
- Duplicate `(symbol, timestamp_ms, trade_id)` entries are removed.
"""

from typing import Dict, Tuple
import pandas as pd

from src.utils.validators import normalize_symbol, parse_timestamp_ms


def clean_tick_dataframe(df: pd.DataFrame) -> Tuple[pd.DataFrame, Dict[str, int]]:
    """
    Validate, normalize, and deduplicate a raw stock tick DataFrame.

    Returns:
        (cleaned_dataframe, stats_dict)
    """
    stats = {
        "input_rows": len(df),
        "dropped_invalid": 0,
        "dropped_duplicates": 0,
        "output_rows": 0,
    }

    if df is None or df.empty:
        return pd.DataFrame(), stats

    working = df.copy()

    # Standardize column names to lowercase
    working.columns = [str(c).strip().lower() for c in working.columns]

    # Map common timestamp aliases if present
    if "timestamp_ms" not in working.columns:
        for alt in ("timestamp", "datetime", "date", "time"):
            if alt in working.columns:
                working["timestamp_ms"] = working[alt]
                break

    required = {"symbol", "trade_id", "timestamp_ms", "price", "volume"}
    missing = required - set(working.columns)
    if missing:
        raise ValueError(f"Dataset is missing required columns: {sorted(missing)}")

    # Clean symbol and trade_id
    valid_rows = []
    invalid_count = 0

    for _, row in working.iterrows():
        try:
            symbol = normalize_symbol(row["symbol"])
            trade_id = str(row["trade_id"]).strip()
            if not trade_id or trade_id.lower() == "nan" or "#" in trade_id:
                raise ValueError("Invalid trade_id")

            ts_ms = parse_timestamp_ms(row["timestamp_ms"])
            price = float(row["price"])
            volume = int(float(row["volume"]))

            if pd.isna(price) or price <= 0 or volume <= 0:
                raise ValueError("Non-positive price or volume")

            exchange = str(row.get("exchange", "NASDAQ") or "NASDAQ").strip().upper()
            source = str(row.get("source", "csv_import") or "csv_import").strip()
            is_synthetic_raw = row.get("is_synthetic", False)
            if isinstance(is_synthetic_raw, str):
                is_synthetic = is_synthetic_raw.strip().lower() in ("true", "1", "yes")
            else:
                is_synthetic = bool(is_synthetic_raw)
            record_type = str(row.get("record_type", "trade_tick") or "trade_tick").strip()

            valid_rows.append(
                {
                    "symbol": symbol,
                    "trade_id": trade_id,
                    "timestamp_ms": ts_ms,
                    "price": round(price, 4),
                    "volume": volume,
                    "exchange": exchange,
                    "source": source,
                    "is_synthetic": is_synthetic,
                    "record_type": record_type,
                }
            )
        except Exception:
            invalid_count += 1

    cleaned = pd.DataFrame(valid_rows)
    stats["dropped_invalid"] = invalid_count

    if cleaned.empty:
        return cleaned, stats

    before_dedup = len(cleaned)
    cleaned = cleaned.drop_duplicates(subset=["symbol", "timestamp_ms", "trade_id"], keep="first")
    cleaned = cleaned.reset_index(drop=True)

    stats["dropped_duplicates"] = before_dedup - len(cleaned)
    stats["output_rows"] = len(cleaned)
    return cleaned, stats
