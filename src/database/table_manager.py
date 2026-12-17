"""
HBase table schema initialization and inspection utilities.

Primary table:
    stock_ticks
Column families:
    - info : Market tick attributes (symbol, timestamp_ms, price, volume, etc.)
    - meta : Ingestion & source metadata (exchange, source, is_synthetic, ingested_at)

IMPORTANT:
    `ensure_stock_ticks_table()` only creates the table if it does NOT exist.
    It never deletes or recreates existing tables on startup, so stored stock
    ticks remain preserved across restarts.
"""

from typing import Dict, List, Optional

from config.hbase_config import HBaseConfig, get_hbase_config
from src.database.hbase_client import HBaseClient
from src.utils.logger import get_logger

logger = get_logger(__name__)


class TableManager:
    """Creates and inspects HBase tables safely without destroying existing data."""

    def __init__(self, client: Optional[HBaseClient] = None, config: Optional[HBaseConfig] = None):
        self.config = config or get_hbase_config()
        self.client = client or HBaseClient(self.config)

    def list_tables(self) -> List[str]:
        """Return all user table names currently registered in HBase."""
        with self.client.connection() as conn:
            return [
                t.decode("utf-8") if isinstance(t, bytes) else str(t)
                for t in conn.tables()
            ]

    def table_exists(self, table_name: Optional[str] = None) -> bool:
        """Check whether a table exists in HBase."""
        target = table_name or self.config.table_name
        return target in self.list_tables()

    def ensure_table(
        self,
        table_name: Optional[str] = None,
        families: Optional[Dict[str, Dict]] = None,
    ) -> bool:
        """
        Create the target table if missing; leave it untouched if it already exists.

        Returns:
            True if the table was newly created, False if it already existed.
        """
        target = table_name or self.config.table_name
        cf_spec = families or self.config.column_families

        with self.client.connection() as conn:
            existing = [
                t.decode("utf-8") if isinstance(t, bytes) else str(t)
                for t in conn.tables()
            ]
            if target in existing:
                logger.info("HBase table '%s' already exists; preserving existing data.", target)
                return False

            logger.info("Creating HBase table '%s' with column families %s", target, list(cf_spec.keys()))
            conn.create_table(target, cf_spec)
            return True

    def get_table_schema(self, table_name: Optional[str] = None) -> Dict[str, dict]:
        """Return column family metadata for a table, or empty dict if missing."""
        target = table_name or self.config.table_name
        with self.client.connection() as conn:
            existing = [
                t.decode("utf-8") if isinstance(t, bytes) else str(t)
                for t in conn.tables()
            ]
            if target not in existing:
                return {}
            table = conn.table(target)
            raw_families = table.families()
            return {
                (k.decode("utf-8") if isinstance(k, bytes) else str(k)): v
                for k, v in raw_families.items()
            }

    def delete_table_if_exists(self, table_name: str) -> bool:
        """
        Drop a table (used ONLY for temporary verification/test tables, never for
        automatically resetting the primary `stock_ticks` table on startup).
        """
        with self.client.connection() as conn:
            existing = [
                t.decode("utf-8") if isinstance(t, bytes) else str(t)
                for t in conn.tables()
            ]
            if table_name not in existing:
                return False
            conn.delete_table(table_name, disable=True)
            logger.info("Deleted temporary HBase table '%s'.", table_name)
            return True
