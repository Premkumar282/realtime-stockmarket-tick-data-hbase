"""
Application settings and path management.

This module uses `pathlib` to dynamically locate the project root directory
relative to this file. That keeps the project portable across any folder on
Windows without hardcoding absolute machine paths.
"""

import os
from pathlib import Path
from dotenv import load_dotenv

# Dynamically resolve the project root directory (parent of the 'config' folder).
PROJECT_ROOT: Path = Path(__file__).resolve().parent.parent

# Load environment variables from .env if present (falls back to OS env vars).
ENV_FILE: Path = PROJECT_ROOT / ".env"
if ENV_FILE.exists():
    load_dotenv(dotenv_path=ENV_FILE)
else:
    # Load .env.example defaults only if neither .env nor env vars override them.
    example_env = PROJECT_ROOT / ".env.example"
    if example_env.exists():
        load_dotenv(dotenv_path=example_env, override=False)

# Project directory paths (all relative to PROJECT_ROOT)
CONFIG_DIR: Path = PROJECT_ROOT / "config"
DATASETS_DIR: Path = PROJECT_ROOT / "datasets"
RAW_DATASETS_DIR: Path = DATASETS_DIR / "raw"
PROCESSED_DATASETS_DIR: Path = DATASETS_DIR / "processed"
RESULTS_DIR: Path = PROJECT_ROOT / "results"
BENCHMARKS_DIR: Path = RESULTS_DIR / "benchmarks"
LOGS_DIR: Path = PROJECT_ROOT / "logs"
DATA_DIR: Path = PROJECT_ROOT / "data"
TOOLS_DIR: Path = PROJECT_ROOT / "tools"

# Ensure key runtime folders exist when the application runs
for _dir in (RAW_DATASETS_DIR, PROCESSED_DATASETS_DIR, BENCHMARKS_DIR, LOGS_DIR, DATA_DIR):
    _dir.mkdir(parents=True, exist_ok=True)

# Software / runtime configuration
JAVA_HOME: str = os.getenv("JAVA_HOME", r"C:\Java\jdk1.8.0_501")
HADOOP_HOME: str = os.getenv("HADOOP_HOME", r"C:\hadoopsetup\hadoop-3.2.4")
HBASE_HOME: str = os.getenv("HBASE_HOME", "")

# Deployment mode: "hdfs" (HBase 2.5.10 + Hadoop HDFS) or "standalone" (local FS)
HBASE_MODE: str = os.getenv("HBASE_MODE", "hdfs").strip().lower()

# Dashboard & logging settings
STREAMLIT_PORT: int = int(os.getenv("STREAMLIT_PORT", "8501"))
LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO").upper()

# Supported stock symbols for default datasets and synthetic generation
DEFAULT_SYMBOLS = ["AAPL", "MSFT", "GOOGL", "AMZN", "TSLA", "NVDA"]
STOCK_METADATA = {
    "AAPL": {"exchange": "NASDAQ", "sector": "Technology", "base_price": 225.0},
    "MSFT": {"exchange": "NASDAQ", "sector": "Technology", "base_price": 430.0},
    "GOOGL": {"exchange": "NASDAQ", "sector": "Communication Services", "base_price": 175.0},
    "AMZN": {"exchange": "NASDAQ", "sector": "Consumer Cyclical", "base_price": 205.0},
    "TSLA": {"exchange": "NASDAQ", "sector": "Consumer Cyclical", "base_price": 250.0},
    "NVDA": {"exchange": "NASDAQ", "sector": "Technology", "base_price": 135.0},
}
