"""
Realistic synthetic stock market tick data generator.

Why do we need a synthetic tick generator?
Free public APIs (like Yahoo Finance) provide 1-minute or daily OHLCV bars,
NOT genuine individual trade-by-trade ticks. When genuine trade ticks are
unavailable—or when we need high-volume datasets (10,000 to 1,000,000 ticks)
for performance benchmarking—this module generates realistic individual trade
ticks and explicitly labels them `is_synthetic = True`.
"""

from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional
import numpy as np
import pandas as pd

from config.settings import DEFAULT_SYMBOLS, STOCK_METADATA


def generate_synthetic_ticks(
    symbols: Optional[List[str]] = None,
    num_ticks: int = 1000,
    start_time: Optional[datetime] = None,
    step_ms_range: tuple = (50, 800),
    seed: Optional[int] = 42,
    source_label: str = "synthetic_tick_generator",
    trade_id_prefix: str = "SYN",
) -> pd.DataFrame:
    """
    Generate realistic synthetic individual stock trade ticks.

    Args:
        symbols: List of ticker symbols (defaults to `DEFAULT_SYMBOLS`).
        num_ticks: Total number of individual trade ticks to generate across symbols.
        start_time: Starting UTC datetime (defaults to 2 hours ago).
        step_ms_range: (min_ms, max_ms) time gap between consecutive ticks.
        seed: Random seed for reproducibility (None for non-deterministic live ticks).
        source_label: Provenance label stored in HBase `meta:source`.
        trade_id_prefix: Prefix for unique trade IDs.

    Returns:
        Pandas DataFrame with columns:
        `symbol`, `trade_id`, `timestamp_ms`, `price`, `volume`, `exchange`,
        `source`, `is_synthetic`, `record_type`.
    """
    if num_ticks <= 0:
        return pd.DataFrame(
            columns=[
                "symbol",
                "trade_id",
                "timestamp_ms",
                "price",
                "volume",
                "exchange",
                "source",
                "is_synthetic",
                "record_type",
            ]
        )

    active_symbols = [s.strip().upper() for s in (symbols or DEFAULT_SYMBOLS) if s.strip()]
    rng = np.random.default_rng(seed)

    if start_time is None:
        base_dt = datetime.now(timezone.utc) - timedelta(hours=2)
    else:
        base_dt = start_time if start_time.tzinfo else start_time.replace(tzinfo=timezone.utc)

    base_ms = int(base_dt.timestamp() * 1000)

    # Distribute ticks across symbols and simulate independent random-walk price paths
    symbol_indices = rng.integers(0, len(active_symbols), size=num_ticks)
    step_gaps = rng.integers(step_ms_range[0], step_ms_range[1] + 1, size=num_ticks)
    timestamps = base_ms + np.cumsum(step_gaps)

    # Track current price per symbol so price movement stays continuous
    current_prices: Dict[str, float] = {
        sym: float(STOCK_METADATA.get(sym, {}).get("base_price", 150.0))
        for sym in active_symbols
    }

    # Pre-draw percentage returns and log-normal trade volumes for speed
    pct_moves = rng.normal(loc=0.0, scale=0.0007, size=num_ticks)
    volumes = np.clip(rng.lognormal(mean=4.2, sigma=0.95, size=num_ticks).astype(int), 1, 50000)

    rows = []
    for idx in range(num_ticks):
        sym = active_symbols[int(symbol_indices[idx])]
        # Apply small random walk move and keep price positive
        new_price = max(1.0, round(current_prices[sym] * (1.0 + float(pct_moves[idx])), 2))
        current_prices[sym] = new_price

        ts_ms = int(timestamps[idx])
        exchange = STOCK_METADATA.get(sym, {}).get("exchange", "NASDAQ")
        trade_id = f"{trade_id_prefix}-{ts_ms}-{idx + 1:07d}"

        rows.append(
            {
                "symbol": sym,
                "trade_id": trade_id,
                "timestamp_ms": ts_ms,
                "price": new_price,
                "volume": int(volumes[idx]),
                "exchange": exchange,
                "source": source_label,
                "is_synthetic": True,
                "record_type": "synthetic_trade_tick",
            }
        )

    return pd.DataFrame(rows)


def generate_live_tick_batch(
    symbols: Optional[List[str]] = None,
    last_prices: Optional[Dict[str, float]] = None,
    ticks_per_batch: int = 12,
) -> pd.DataFrame:
    """
    Generate a small batch of near-real-time synthetic ticks anchored at the current UTC time.
    Used for incremental ingestion and controlled live tick simulation in the dashboard.
    """
    active_symbols = [s.strip().upper() for s in (symbols or DEFAULT_SYMBOLS) if s.strip()]
    rng = np.random.default_rng()
    now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)

    prices = {
        sym: float((last_prices or {}).get(sym, STOCK_METADATA.get(sym, {}).get("base_price", 150.0)))
        for sym in active_symbols
    }

    rows = []
    for i in range(ticks_per_batch):
        sym = active_symbols[i % len(active_symbols)]
        delta = float(rng.normal(0.0, 0.0012))
        prices[sym] = max(1.0, round(prices[sym] * (1.0 + delta), 2))
        ts_ms = now_ms + i * int(rng.integers(20, 120))
        volume = int(np.clip(rng.lognormal(mean=4.0, sigma=0.8), 5, 10000))
        exchange = STOCK_METADATA.get(sym, {}).get("exchange", "NASDAQ")

        rows.append(
            {
                "symbol": sym,
                "trade_id": f"LIVE-{ts_ms}-{i + 1:04d}-{int(rng.integers(100, 999))}",
                "timestamp_ms": ts_ms,
                "price": prices[sym],
                "volume": volume,
                "exchange": exchange,
                "source": "synthetic_live_stream",
                "is_synthetic": True,
                "record_type": "synthetic_trade_tick",
            }
        )

    return pd.DataFrame(rows)
