"""Unit tests for HBase row-key generation, parsing, and time-range scan bounds."""

import pytest

from src.database.row_key import (
    MAX_TIMESTAMP_MS,
    build_row_key,
    build_symbol_prefix,
    build_time_range_bounds,
    decode_reverse_timestamp,
    make_reverse_timestamp,
    parse_row_key,
)


def test_reverse_timestamp_ordering():
    older = make_reverse_timestamp(1_700_000_001_000)
    newer = make_reverse_timestamp(1_700_000_002_000)
    assert len(older) == 13
    assert len(newer) == 13
    # Newer timestamp must sort lexicographically BEFORE older timestamp
    assert newer < older
    assert decode_reverse_timestamp(older) == 1_700_000_001_000


def test_build_and_parse_row_key_roundtrip():
    rk = build_row_key("aapl", 1_700_000_123_456, "T0001")
    parsed = parse_row_key(rk)
    assert parsed["symbol"] == "AAPL"
    assert parsed["timestamp_ms"] == 1_700_000_123_456
    assert parsed["trade_id"] == "T0001"


def test_row_key_rejects_delimiter_and_out_of_range():
    with pytest.raises(ValueError):
        build_row_key("AA#PL", 1_700_000_000_000, "T1")
    with pytest.raises(ValueError):
        build_row_key("AAPL", 1_700_000_000_000, "T#1")
    with pytest.raises(ValueError):
        make_reverse_timestamp(-1)
    with pytest.raises(ValueError):
        make_reverse_timestamp(MAX_TIMESTAMP_MS + 1)


def test_time_range_bounds_include_endpoints():
    start_ms = 1_700_000_010_000
    end_ms = 1_700_000_020_000
    row_start, row_stop = build_time_range_bounds("AAPL", start_ms, end_ms)

    k_in_start = build_row_key("AAPL", start_ms, "ZZZ")
    k_in_end = build_row_key("AAPL", end_ms, "001")
    k_before = build_row_key("AAPL", start_ms - 1, "001")
    k_after = build_row_key("AAPL", end_ms + 1, "ZZZ")

    assert row_start <= k_in_end < row_stop
    assert row_start <= k_in_start < row_stop
    assert k_after < row_start
    assert k_before >= row_stop
    assert build_symbol_prefix("aapl") == b"AAPL#"
