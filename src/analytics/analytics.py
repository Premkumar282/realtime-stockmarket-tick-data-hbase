"""
Stock market tick analytics powered by Pandas and NumPy.

Every metric here is computed strictly from DataFrames retrieved from HBase.
Nothing is hardcoded or fabricated.
"""

from typing import Dict
import numpy as np
import pandas as pd


def compute_symbol_metrics(df: pd.DataFrame) -> Dict[str, object]:
    """
    Compute core market metrics for a tick DataFrame (typically one stock symbol).

    Metrics calculated:
    - tick_count
    - avg_price, min_price, max_price, latest_price, first_price
    - total_volume
    - vwap: Sum(Price * Volume) / Sum(Volume)
    - price_change, pct_change (chronological: latest minus earliest)
    - price_std (standard deviation of tick prices)
    """
    if df is None or df.empty:
        return {
            "tick_count": 0,
            "avg_price": 0.0,
            "min_price": 0.0,
            "max_price": 0.0,
            "first_price": 0.0,
            "latest_price": 0.0,
            "total_volume": 0,
            "vwap": 0.0,
            "price_change": 0.0,
            "pct_change": 0.0,
            "price_std": 0.0,
        }

    working = df.dropna(subset=["price", "volume", "timestamp_ms"]).copy()
    if working.empty:
        return compute_symbol_metrics(pd.DataFrame())

    working = working.sort_values("timestamp_ms", ascending=True)
    prices = working["price"].to_numpy(dtype=float)
    volumes = working["volume"].to_numpy(dtype=float)

    # Filter out any non-positive volumes safely when computing VWAP
    valid_vol_mask = volumes > 0
    total_volume = int(np.sum(volumes[valid_vol_mask])) if np.any(valid_vol_mask) else 0

    if total_volume > 0:
        vwap = float(
            np.sum(prices[valid_vol_mask] * volumes[valid_vol_mask]) / np.sum(volumes[valid_vol_mask])
        )
    else:
        vwap = float(np.mean(prices))

    first_price = float(prices[0])
    latest_price = float(prices[-1])
    price_change = latest_price - first_price
    pct_change = (price_change / first_price * 100.0) if first_price > 0 else 0.0

    return {
        "tick_count": int(len(working)),
        "avg_price": round(float(np.mean(prices)), 4),
        "min_price": round(float(np.min(prices)), 4),
        "max_price": round(float(np.max(prices)), 4),
        "first_price": round(first_price, 4),
        "latest_price": round(latest_price, 4),
        "total_volume": total_volume,
        "vwap": round(vwap, 4),
        "price_change": round(price_change, 4),
        "pct_change": round(pct_change, 4),
        "price_std": round(float(np.std(prices, ddof=0)), 4),
    }


def compute_stock_comparison(df: pd.DataFrame) -> pd.DataFrame:
    """
    Compute per-symbol analytics across a multi-stock tick DataFrame.
    """
    if df is None or df.empty or "symbol" not in df.columns:
        return pd.DataFrame(
            columns=[
                "symbol",
                "tick_count",
                "latest_price",
                "avg_price",
                "vwap",
                "min_price",
                "max_price",
                "total_volume",
                "price_change",
                "pct_change",
            ]
        )

    rows = []
    for symbol, group in df.groupby("symbol"):
        metrics = compute_symbol_metrics(group)
        metrics["symbol"] = symbol
        rows.append(metrics)

    result = pd.DataFrame(rows)
    column_order = [
        "symbol",
        "tick_count",
        "latest_price",
        "avg_price",
        "vwap",
        "min_price",
        "max_price",
        "total_volume",
        "price_change",
        "pct_change",
        "price_std",
    ]
    return result[column_order].sort_values("symbol").reset_index(drop=True)


def compute_time_summary(df: pd.DataFrame, freq: str = "1min") -> pd.DataFrame:
    """
    Aggregate individual ticks into time-bucketed summaries (OHLC, VWAP, volume, tick_count).

    Args:
        df: Tick DataFrame retrieved from HBase.
        freq: Pandas resample frequency string such as '10s', '1min', '5min', '1h'.
    """
    if df is None or df.empty:
        return pd.DataFrame()

    working = df.dropna(subset=["price", "volume", "timestamp_ms"]).copy()
    if working.empty:
        return pd.DataFrame()

    working["dt"] = pd.to_datetime(working["timestamp_ms"], unit="ms", utc=True)
    working["notional"] = working["price"].astype(float) * working["volume"].astype(float)
    working = working.sort_values("dt").set_index("dt")

    grouped = working.resample(freq)
    summary = pd.DataFrame(
        {
            "open": grouped["price"].first(),
            "high": grouped["price"].max(),
            "low": grouped["price"].min(),
            "close": grouped["price"].last(),
            "avg_price": grouped["price"].mean(),
            "volume": grouped["volume"].sum(),
            "notional": grouped["notional"].sum(),
            "tick_count": grouped["price"].count(),
        }
    )

    # Drop empty time windows with zero ticks
    summary = summary[summary["tick_count"] > 0].copy()
    summary["vwap"] = np.where(
        summary["volume"] > 0,
        summary["notional"] / summary["volume"],
        summary["avg_price"],
    )
    summary = summary.drop(columns=["notional"]).reset_index()
    return summary.round({"open": 4, "high": 4, "low": 4, "close": 4, "avg_price": 4, "vwap": 4})
