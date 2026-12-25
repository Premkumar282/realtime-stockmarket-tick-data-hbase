"""Unit tests for stock tick validation and DataFrame cleaning."""

import pandas as pd

from src.data.data_cleaner import clean_tick_dataframe
from src.utils.validators import parse_timestamp_ms


def test_parse_timestamp_formats():
    ts_iso = parse_timestamp_ms("2026-01-15T10:30:00Z")
    ts_sec = parse_timestamp_ms(1700000000)
    ts_ms = parse_timestamp_ms(1700000000123)
    assert ts_iso > 0
    assert ts_sec == 1700000000000
    assert ts_ms == 1700000000123


def test_clean_tick_dataframe_removes_invalid_and_duplicates():
    raw = pd.DataFrame(
        [
            {
                "symbol": " aapl ",
                "trade_id": "T1",
                "timestamp_ms": 1700000001000,
                "price": 190.5,
                "volume": 100,
            },
            # Duplicate of T1
            {
                "symbol": "AAPL",
                "trade_id": "T1",
                "timestamp_ms": 1700000001000,
                "price": 190.5,
                "volume": 100,
            },
            # Invalid negative price
            {
                "symbol": "MSFT",
                "trade_id": "T2",
                "timestamp_ms": 1700000002000,
                "price": -10.0,
                "volume": 50,
            },
            # Invalid zero volume
            {
                "symbol": "MSFT",
                "trade_id": "T3",
                "timestamp_ms": 1700000003000,
                "price": 350.0,
                "volume": 0,
            },
            # Valid second row
            {
                "symbol": "msft",
                "trade_id": "T4",
                "timestamp_ms": 1700000004000,
                "price": 351.25,
                "volume": 200,
            },
        ]
    )

    cleaned, stats = clean_tick_dataframe(raw)
    assert stats["input_rows"] == 5
    assert stats["dropped_invalid"] == 2
    assert stats["dropped_duplicates"] == 1
    assert stats["output_rows"] == 2
    assert list(cleaned["symbol"]) == ["AAPL", "MSFT"]
