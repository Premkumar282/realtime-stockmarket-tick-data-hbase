"""
Apache HBase connection management via HappyBase and the HBase Thrift server.

This module provides a simple, beginner-friendly wrapper around `happybase.Connection`
so the rest of the application can connect, verify health, open tables, and close
connections cleanly without duplicating Thrift connection boilerplate.
"""

from contextlib import contextmanager
from typing import Generator, List, Optional

import happybase

from config.hbase_config import HBaseConfig, get_hbase_config
from src.utils.logger import get_logger

logger = get_logger(__name__)


class HBaseClient:
    """Manages connections to the Apache HBase Thrift server."""

    def __init__(self, config: Optional[HBaseConfig] = None):
        self.config = config or get_hbase_config()

    def create_connection(self) -> happybase.Connection:
        """
        Open a fresh HappyBase connection to the configured HBase Thrift server.

        Note: HappyBase connections are not thread-safe, so creating a dedicated
        connection per operation or context block avoids socket corruption in Streamlit.
        """
        conn = happybase.Connection(
            host=self.config.host,
            port=self.config.thrift_port,
            timeout=self.config.timeout_ms,
            autoconnect=True,
        )
        return conn

    @contextmanager
    def connection(self) -> Generator[happybase.Connection, None, None]:
        """Context manager that opens and automatically closes an HBase connection."""
        conn = self.create_connection()
        try:
            yield conn
        finally:
            try:
                conn.close()
            except Exception as exc:  # pragma: no cover - defensive cleanup
                logger.warning("Error closing HBase connection: %s", exc)

    def check_connection(self) -> dict:
        """
        Verify live connectivity to HBase by listing existing tables.

        Returns a status dictionary with `connected`, `tables`, and `error` (if any).
        """
        try:
            with self.connection() as conn:
                raw_tables = conn.tables()
                tables: List[str] = [
                    t.decode("utf-8") if isinstance(t, bytes) else str(t)
                    for t in raw_tables
                ]
            return {
                "connected": True,
                "host": self.config.host,
                "port": self.config.thrift_port,
                "mode": self.config.mode,
                "tables": tables,
                "error": None,
            }
        except Exception as exc:
            logger.error("HBase connection check failed: %s", exc)
            return {
                "connected": False,
                "host": self.config.host,
                "port": self.config.thrift_port,
                "mode": self.config.mode,
                "tables": [],
                "error": str(exc),
            }
