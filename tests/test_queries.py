"""Integration tests for HBase queries against a live Apache HBase instance."""

import pandas as pd
import pytest

from config.hbase_config import get_hbase_config
from src.database.hbase_client import HBaseClient
from src.database.queries import StockTickQueryService
from src.database.table_manager import TableManager
from src.ingestion.batch_ingestion import ingest_dataframe_to_hbase

TEST_TABLE = "_pytest_query_ticks"


@pytest.fixture(scope="module")
def populated_query_service():
    cfg = get_hbase_config()
    test_cfg = type(cfg)(**{**cfg.__dict__, "table_name": TEST_TABLE})
    client = HBaseClient(test_cfg)
    status = client.check_connection()
    if not status["connected"]:
        pytest.fail(f"HBase must be running for query integration tests: {status['error']}")

    tm = TableManager(client, test_cfg)
    tm.delete_table_if_exists(TEST_TABLE)
    tm.ensure_table(TEST_TABLE)

    sample_df = pd.DataFrame(
        [
            {"symbol": "AAPL", "trade_id": "Q1", "timestamp_ms": 1700000001000, "price": 180.0, "volume": 50, "exchange": "NASDAQ", "source": "pytest", "is_synthetic": True},
            {"symbol": "AAPL", "trade_id": "Q2", "timestamp_ms": 1700000002000, "price": 185.0, "volume": 150, "exchange": "NASDAQ", "source": "pytest", "is_synthetic": True},
            {"symbol": "AAPL", "trade_id": "Q3", "timestamp_ms": 1700000003000, "price": 190.0, "volume": 300, "exchange": "NASDAQ", "source": "pytest", "is_synthetic": True},
            {"symbol": "MSFT", "trade_id": "Q4", "timestamp_ms": 1700000002500, "price": 410.0, "volume": 200, "exchange": "NASDAQ", "source": "pytest", "is_synthetic": True},
        ]
    )
    ingest_dataframe_to_hbase(
        sample_df,
        client=client,
        config=test_cfg,
        table_name=TEST_TABLE,
        batch_size=10,
        clean_first=True,
        record_history=False,
        run_label="pytest_query_seed",
    )

    yield StockTickQueryService(client, test_cfg)
    tm.delete_table_if_exists(TEST_TABLE)


def test_latest_tick_and_latest_n(populated_query_service):
    latest, lat_ms = populated_query_service.get_latest_tick("AAPL")
    assert latest is not None
    assert latest["trade_id"] == "Q3"
    assert latest["price"] == pytest.approx(190.0)
    assert lat_ms >= 0

    df_n, _ = populated_query_service.get_latest_n_ticks("AAPL", n=2)
    assert list(df_n["trade_id"]) == ["Q3", "Q2"]


def test_time_range_scan(populated_query_service):
    df_range, _ = populated_query_service.get_ticks_by_time_range(
        "AAPL", start_ms=1700000001500, end_ms=1700000002500
    )
    assert list(df_range["trade_id"]) == ["Q2"]


def test_price_volume_and_multi_symbol_filters(populated_query_service):
    df_p, _ = populated_query_service.query_ticks(
        symbols=["AAPL"], min_price=182.0, max_price=188.0
    )
    assert list(df_p["trade_id"]) == ["Q2"]

    df_v, _ = populated_query_service.query_ticks(
        symbols=["AAPL"], min_volume=200, max_volume=500
    )
    assert list(df_v["trade_id"]) == ["Q3"]

    df_multi, _ = populated_query_service.query_ticks(
        symbols=["AAPL", "MSFT"], min_volume=150
    )
    assert set(df_multi["trade_id"]) == {"Q2", "Q3", "Q4"}
