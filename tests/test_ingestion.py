"""Integration tests for batch ingestion against a live Apache HBase instance."""

import pandas as pd
import pytest

from config.hbase_config import get_hbase_config
from src.data.data_generator import generate_synthetic_ticks
from src.database.hbase_client import HBaseClient
from src.database.queries import StockTickQueryService
from src.database.table_manager import TableManager
from src.ingestion.batch_ingestion import ingest_dataframe_to_hbase

TEST_TABLE = "_pytest_ingestion_ticks"


@pytest.fixture(scope="module")
def hbase_env():
    cfg = get_hbase_config()
    test_cfg = type(cfg)(**{**cfg.__dict__, "table_name": TEST_TABLE})
    client = HBaseClient(test_cfg)
    status = client.check_connection()
    if not status["connected"]:
        pytest.fail(f"HBase must be running for integration tests: {status['error']}")

    tm = TableManager(client, test_cfg)
    tm.delete_table_if_exists(TEST_TABLE)
    tm.ensure_table(TEST_TABLE)
    yield test_cfg, client, tm
    tm.delete_table_if_exists(TEST_TABLE)


def test_batch_ingestion_and_idempotency(hbase_env):
    test_cfg, client, _ = hbase_env
    df = generate_synthetic_ticks(symbols=["AAPL", "MSFT"], num_ticks=60, seed=11)

    res1 = ingest_dataframe_to_hbase(
        df,
        client=client,
        config=test_cfg,
        table_name=TEST_TABLE,
        batch_size=25,
        clean_first=True,
        record_history=False,
        run_label="pytest_batch_1",
    )
    assert res1["succeeded"] == 60
    assert res1["failed"] == 0

    # Re-ingest exact same rows; deterministic row keys prevent duplicates
    res2 = ingest_dataframe_to_hbase(
        df,
        client=client,
        config=test_cfg,
        table_name=TEST_TABLE,
        batch_size=25,
        clean_first=True,
        record_history=False,
        run_label="pytest_batch_idempotent",
    )
    assert res2["succeeded"] == 60

    qs = StockTickQueryService(client, test_cfg)
    total, _ = qs.count_ticks()
    assert total == 60
