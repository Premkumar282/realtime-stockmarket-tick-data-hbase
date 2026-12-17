"""
Dataset loading utilities for genuine Yahoo Finance historical bars and local CSV files.

Important Data Integrity Distinction:
Yahoo Finance provides 1-minute (or daily) OHLCV bars, NOT individual trade ticks.
This module:
1. Fetches genuine 1-minute historical OHLCV bars from Yahoo Finance when network
   access is available, saving them under `datasets/raw/` with `record_type = "ohlcv_1m_bar"`.
2. Can optionally expand those genuine 1-minute OHLCV bars into realistic intra-minute
   replay ticks (`record_type = "ohlcv_derived_synthetic_tick"`, `is_synthetic = True`)
   so users clearly know what is genuine historical market data vs. synthetic tick expansion.
3. Falls back cleanly to synthetic tick generation if Yahoo Finance is unreachable.
"""

from pathlib import Path
from typing import List, Optional, Tuple
import numpy as np
import pandas as pd

from config.settings import DEFAULT_SYMBOLS, PROCESSED_DATASETS_DIR, RAW_DATASETS_DIR, STOCK_METADATA
from src.data.data_generator import generate_synthetic_ticks
from src.utils.logger import get_logger
from src.utils.validators import parse_timestamp_ms

logger = get_logger(__name__)


def fetch_yfinance_1m_bars(
    symbols: Optional[List[str]] = None,
    period: str = "1d",
    interval: str = "1m",
    save_csv: bool = True,
) -> Tuple[pd.DataFrame, Optional[str]]:
    """
    Download genuine historical 1-minute OHLCV bars using `yfinance` (no API key needed).

    Returns:
        (DataFrame of OHLCV-based records, error_message_or_None).
        Note: Each row is clearly tagged `record_type='ohlcv_1m_bar'` and
        `source='yahoo_finance_1m_ohlcv'`, NOT misrepresented as raw trade ticks.
    """
    try:
        import yfinance as yf
    except ImportError as exc:
        return pd.DataFrame(), f"yfinance not installed: {exc}"

    active_symbols = [s.strip().upper() for s in (symbols or DEFAULT_SYMBOLS) if s.strip()]
    collected_frames: List[pd.DataFrame] = []
    errors: List[str] = []

    for sym in active_symbols:
        try:
            ticker = yf.Ticker(sym)
            hist = ticker.history(period=period, interval=interval)
            if hist is None or hist.empty:
                errors.append(f"{sym}: empty response")
                continue

            hist = hist.reset_index()
            ts_col = "Datetime" if "Datetime" in hist.columns else "Date"

            for idx, row in hist.iterrows():
                ts_ms = parse_timestamp_ms(row[ts_col].to_pydatetime())
                close_price = round(float(row["Close"]), 2)
                volume = max(1, int(row["Volume"])) if pd.notna(row["Volume"]) else 1
                exchange = STOCK_METADATA.get(sym, {}).get("exchange", "NASDAQ")

                collected_frames.append(
                    pd.DataFrame(
                        [
                            {
                                "symbol": sym,
                                "trade_id": f"YF1M-{sym}-{ts_ms}-{idx:05d}",
                                "timestamp_ms": ts_ms,
                                "price": close_price,
                                "volume": volume,
                                "exchange": exchange,
                                "source": "yahoo_finance_1m_ohlcv",
                                "is_synthetic": False,
                                "record_type": "ohlcv_1m_bar",
                                "open": round(float(row["Open"]), 2),
                                "high": round(float(row["High"]), 2),
                                "low": round(float(row["Low"]), 2),
                                "close": close_price,
                            }
                        ]
                    )
                )
        except Exception as exc:
            logger.warning("Failed downloading %s from Yahoo Finance: %s", sym, exc)
            errors.append(f"{sym}: {exc}")

    if not collected_frames:
        err_msg = "; ".join(errors) if errors else "No data returned from Yahoo Finance."
        return pd.DataFrame(), err_msg

    df = pd.concat(collected_frames, ignore_index=True)
    if save_csv:
        out_path = RAW_DATASETS_DIR / "yahoo_finance_1m_bars.csv"
        df.to_csv(out_path, index=False)
        logger.info("Saved %d Yahoo Finance 1-minute bars to %s", len(df), out_path)

    return df, ("; ".join(errors) if errors else None)


def expand_ohlcv_bars_to_synthetic_ticks(
    bars_df: pd.DataFrame,
    ticks_per_bar: int = 5,
    seed: int = 42,
) -> pd.DataFrame:
    """
    Expand genuine 1-minute OHLCV bars into intra-minute synthetic trade ticks.

    Each generated tick stays strictly within the bar's [Low, High] price band,
    sums approximately to the bar's volume, and is explicitly marked
    `is_synthetic=True` and `source='yfinance_1m_derived_ticks'`.
    """
    if bars_df.empty:
        return pd.DataFrame()

    rng = np.random.default_rng(seed)
    tick_rows = []

    for bar_idx, row in bars_df.iterrows():
        sym = str(row["symbol"]).upper()
        base_ts = int(row["timestamp_ms"])
        low_p = float(row.get("low", row["price"]))
        high_p = float(row.get("high", row["price"]))
        open_p = float(row.get("open", row["price"]))
        close_p = float(row.get("close", row["price"]))
        total_vol = max(ticks_per_bar, int(row["volume"]))

        # Split bar volume proportionally across intra-minute ticks
        weights = rng.dirichlet(np.ones(ticks_per_bar))
        vols = np.maximum(1, np.round(weights * total_vol).astype(int))

        for j in range(ticks_per_bar):
            if j == 0:
                price = round(open_p, 2)
            elif j == ticks_per_bar - 1:
                price = round(close_p, 2)
            else:
                price = round(float(rng.uniform(low_p, max(low_p, high_p))), 2)

            ts_ms = base_ts + j * (60_000 // max(1, ticks_per_bar))
            tick_rows.append(
                {
                    "symbol": sym,
                    "trade_id": f"YFTK-{sym}-{ts_ms}-{bar_idx}-{j}",
                    "timestamp_ms": ts_ms,
                    "price": max(0.01, price),
                    "volume": int(vols[j]),
                    "exchange": row.get("exchange", "NASDAQ"),
                    "source": "yfinance_1m_derived_ticks",
                    "is_synthetic": True,
                    "record_type": "ohlcv_derived_synthetic_tick",
                }
            )

    return pd.DataFrame(tick_rows)


def load_csv_dataset(csv_path: Path) -> pd.DataFrame:
    """Load a stock dataset CSV file from disk using relative or resolved Path."""
    path = Path(csv_path)
    if not path.exists():
        raise FileNotFoundError(f"Dataset file not found: {path}")
    return pd.read_csv(path)


def prepare_default_dataset(
    symbols: Optional[List[str]] = None,
    prefer_yfinance: bool = True,
    synthetic_count: int = 3000,
) -> Tuple[pd.DataFrame, str]:
    """
    Prepare a ready-to-ingest dataset:
    1. Try downloading genuine 1-minute historical bars from Yahoo Finance.
       If available, save raw bars AND also create a clean tick-replay CSV.
    2. If Yahoo Finance is unavailable or returns nothing, generate synthetic ticks
       and save them under `datasets/processed/default_synthetic_ticks.csv`.

    Returns:
        (DataFrame, description_of_dataset_source)
    """
    if prefer_yfinance:
        bars_df, err = fetch_yfinance_1m_bars(symbols=symbols, period="1d", interval="1m")
        if not bars_df.empty:
            derived_df = expand_ohlcv_bars_to_synthetic_ticks(bars_df, ticks_per_bar=5)
            out_path = PROCESSED_DATASETS_DIR / "yfinance_derived_ticks.csv"
            derived_df.to_csv(out_path, index=False)
            return derived_df, (
                f"Downloaded {len(bars_df)} genuine Yahoo Finance 1-min OHLCV bars "
                f"and expanded to {len(derived_df)} labeled intra-minute replay ticks."
            )
        logger.warning("Yahoo Finance fetch skipped/failed (%s); using synthetic generator.", err)

    syn_df = generate_synthetic_ticks(symbols=symbols, num_ticks=synthetic_count, seed=42)
    out_path = PROCESSED_DATASETS_DIR / "default_synthetic_ticks.csv"
    syn_df.to_csv(out_path, index=False)
    return syn_df, f"Generated {len(syn_df)} synthetic individual trade ticks."
