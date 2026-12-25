"""Unit tests for Pandas/NumPy stock market analytics calculations."""

import pandas as pd
import pytest

from src.analytics.analytics import (
    compute_stock_comparison,
    compute_symbol_metrics,
    compute_time_summary,
)


def test_compute_symbol_metrics_and_vwap():
    df = pd.DataFrame(
        [
            {"symbol": "AAPL", "timestamp_ms": 1700000001000, "price": 100.0, "volume": 10},
            {"symbol": "AAPL", "timestamp_ms": 1700000002000, "price": 110.0, "volume": 30},
        ]
    )
    m = compute_symbol_metrics(df)
    # VWAP = (100*10 + 110*30) / (10 + 30) = 4300 / 40 = 107.5
    assert m["tick_count"] == 2
    assert m["avg_price"] == pytest.approx(105.0)
    assert m["min_price"] == pytest.approx(100.0)
    assert m["max_price"] == pytest.approx(110.0)
    assert m["total_volume"] == 40
    assert m["vwap"] == pytest.approx(107.5)
    assert m["price_change"] == pytest.approx(10.0)
    assert m["pct_change"] == pytest.approx(10.0)


def test_compute_symbol_metrics_handles_empty_and_zero_volume():
    empty_metrics = compute_symbol_metrics(pd.DataFrame())
    assert empty_metrics["tick_count"] == 0
    assert empty_metrics["vwap"] == 0.0

    zero_vol_df = pd.DataFrame(
        [{"symbol": "AAPL", "timestamp_ms": 1700000001000, "price": 150.0, "volume": 0}]
    )
    m = compute_symbol_metrics(zero_vol_df)
    assert m["total_volume"] == 0
    assert m["vwap"] == pytest.approx(150.0)


def test_stock_comparison_and_time_summary():
    df = pd.DataFrame(
        [
            {"symbol": "AAPL", "timestamp_ms": 1700000000000, "price": 200.0, "volume": 50},
            {"symbol": "AAPL", "timestamp_ms": 1700000030000, "price": 202.0, "volume": 50},
            {"symbol": "MSFT", "timestamp_ms": 1700000000000, "price": 400.0, "volume": 20},
        ]
    )
    cmp_df = compute_stock_comparison(df)
    assert list(cmp_df["symbol"]) == ["AAPL", "MSFT"]
    buckets = compute_time_summary(df[df["symbol"] == "AAPL"], freq="1min")
    assert len(buckets) == 1
    assert float(buckets.iloc[0]["vwap"]) == pytest.approx(201.0)
