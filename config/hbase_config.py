"""
Apache HBase connection and schema configuration.

Centralizes all HBase host/port settings, table names, column families,
and Thrift connection options so every module reads from one source of truth.
"""

import os
from dataclasses import dataclass
from typing import Dict

from config.settings import HBASE_MODE


def _get_env_or_secret(key: str, default: str) -> str:
    """Read configuration from environment variables, falling back to Streamlit secrets."""
    val = os.getenv(key)
    if val is not None and str(val).strip() != "":
        return str(val).strip()
    try:
        import streamlit as st

        if key in st.secrets:
            return str(st.secrets[key]).strip()
    except Exception:
        pass
    return default


@dataclass(frozen=True)
class HBaseConfig:
    """Configuration container for Apache HBase Thrift connectivity and schema."""

    host: str = _get_env_or_secret("HBASE_HOST", "localhost")
    thrift_port: int = int(_get_env_or_secret("HBASE_THRIFT_PORT", "9091"))
    thrift_info_port: int = int(_get_env_or_secret("HBASE_THRIFT_INFO_PORT", "9096"))
    master_port: int = int(_get_env_or_secret("HBASE_MASTER_PORT", "16000"))
    master_info_port: int = int(_get_env_or_secret("HBASE_MASTER_INFO_PORT", "16010"))
    regionserver_port: int = int(_get_env_or_secret("HBASE_REGIONSERVER_PORT", "16020"))
    regionserver_info_port: int = int(_get_env_or_secret("HBASE_REGIONSERVER_INFO_PORT", "16030"))
    zookeeper_port: int = int(_get_env_or_secret("HBASE_ZOOKEEPER_PORT", "2181"))

    mode: str = _get_env_or_secret("HBASE_MODE", HBASE_MODE).lower()
    hdfs_namenode_host: str = _get_env_or_secret("HDFS_NAMENODE_HOST", "localhost")
    hdfs_namenode_port: int = int(_get_env_or_secret("HDFS_NAMENODE_PORT", "9820"))
    hdfs_namenode_ui_port: int = int(_get_env_or_secret("HDFS_NAMENODE_UI_PORT", "9870"))
    hdfs_hbase_root: str = _get_env_or_secret(
        "HDFS_HBASE_ROOT", "hdfs://localhost:9820/hbase-stock-project"
    )

    table_name: str = _get_env_or_secret("HBASE_TABLE_NAME", "stock_ticks")
    batch_size: int = int(_get_env_or_secret("HBASE_BATCH_SIZE", "500"))
    timeout_ms: int = int(_get_env_or_secret("HBASE_TIMEOUT_MS", "30000"))

    # Column families for the primary 'stock_ticks' table:
    # - 'info': Core market trade attributes (symbol, timestamp, price, volume, etc.)
    # - 'meta': Provenance & pipeline metadata (exchange, source, ingestion_time, etc.)
    column_families: Dict[str, Dict] = None  # populated in __post_init__

    def __post_init__(self):
        if self.column_families is None:
            object.__setattr__(
                self,
                "column_families",
                {
                    "info": {"max_versions": 1},
                    "meta": {"max_versions": 1},
                },
            )


def get_hbase_config() -> HBaseConfig:
    """Return an initialized HBaseConfig object from current environment settings."""
    return HBaseConfig()
