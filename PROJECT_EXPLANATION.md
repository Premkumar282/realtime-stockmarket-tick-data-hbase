# Project Explanation & Viva Preparation Guide

**Project Title:** Real-Time Stock Market Tick Data Storage & Query System  
**Course:** INT312 – Big Data Fundamentals  

This document explains how the entire project works from end to end in beginner-friendly language so you can understand every file, demonstrate the live system, and answer faculty viva questions confidently.

---

## 1. Complete Project Workflow

1. **Data Sources (`src/data/`):**
   - When network access is available, `dataset_loader.py` downloads **1-minute historical OHLCV bars** from Yahoo Finance (saved to `datasets/raw/yahoo_finance_1m_bars.csv`). Because 1-minute bars are *not* individual trade-by-trade ticks, we expand them into labeled intra-minute replay ticks (`is_synthetic=True`, `source=yfinance_1m_derived_ticks`).
   - When offline or generating high-volume benchmark data, `data_generator.py` generates realistic synthetic individual trade ticks (`is_synthetic=True`, `source=synthetic_tick_generator`).
2. **Validation & Cleaning (`src/data/data_cleaner.py` & `src/utils/validators.py`):**
   - Uppercases stock symbols, parses timestamps into 13-digit UTC epoch milliseconds, rejects non-positive prices/volumes, and removes duplicate `(symbol, timestamp_ms, trade_id)` rows.
3. **Row-Key Generation (`src/database/row_key.py`):**
   - Converts each tick into a deterministic HBase row key:
     `<SYMBOL>#<REVERSE_TIMESTAMP_13_DIGITS>#<TRADE_ID>`
4. **Batch Ingestion into Apache HBase (`src/ingestion/`):**
   - `batch_ingestion.py` groups ticks into batches (default `500` rows per Thrift call) and writes them into the HBase table `stock_ticks` across two column families (`info` and `meta`).
   - `HMaster` and `HRegionServer` persist the WALs (Write-Ahead Logs) and HFiles in **Hadoop 3.2.4 HDFS** (`hdfs://localhost:9820/hbase-stock-project`).
5. **Query & Analytics (`src/database/queries.py` & `src/analytics/analytics.py`):**
   - Queries connect directly to HBase via Thrift (`localhost:9091`) using `row_prefix` and `row_start`/`row_stop` range scans—avoiding full table scans.
   - Pandas and NumPy compute VWAP, average/min/max prices, total volume, price changes, and time-bucketed summaries strictly from HBase query results.
6. **Interactive Visualization (`app.py` & `src/dashboard/`):**
   - Streamlit displays 5 interactive tabs (Market Overview, Deep-Dive & Plotly Charts, Query Explorer, Ingestion & Monitoring, Benchmarks & Architecture) backed live by HBase.

---

## 2. Module-by-Module Explanation

### `config/settings.py` & `config/hbase_config.py`
- **What it does:** Dynamically finds the project root using `Path(__file__).resolve().parent.parent`, loads `.env`, and exposes paths, ports, and HBase schema settings (`stock_ticks`, `info`, `meta`).
- **Why required:** Keeps the project portable across folders and keeps configuration separate from code.
- **Important functions:** `get_hbase_config()` returns an `HBaseConfig` dataclass.

### `src/data/dataset_loader.py` & `src/data/data_generator.py`
- **What they do:** Download real 1-minute Yahoo Finance historical OHLCV bars (`fetch_yfinance_1m_bars`), expand them safely (`expand_ohlcv_bars_to_synthetic_ticks`), or generate pure synthetic trade ticks (`generate_synthetic_ticks`, `generate_live_tick_batch`).
- **Why required:** Free APIs rarely expose free individual trade-by-trade tick feeds, so we clearly distinguish genuine 1-minute historical bars from synthetic trade ticks.
- **Example output:** A DataFrame with columns `symbol`, `trade_id`, `timestamp_ms`, `price`, `volume`, `exchange`, `source`, `is_synthetic`, `record_type`.

### `src/data/data_cleaner.py`
- **What it does:** Cleans raw DataFrames before database ingestion (`clean_tick_dataframe`).
- **Why required:** Prevents bad timestamps, missing prices, negative volumes, or `#` characters in symbols/IDs from corrupting HBase row keys or analytics.
- **Example input/output:** Input of 5 rows with 1 negative price and 1 duplicate -> Output of 3 clean rows + stats dictionary (`dropped_invalid=1`, `dropped_duplicates=1`).

### `src/database/row_key.py`
- **What it does:** Builds and parses `<SYMBOL>#<REVERSE_TIMESTAMP>#<TRADE_ID>` row keys and computes `row_start` / `row_stop` scan bounds.
- **Important functions:**
  - `make_reverse_timestamp(ts_ms)`: computes `9999999999999 - ts_ms` padded to 13 digits.
  - `build_row_key(symbol, ts_ms, trade_id)`: encodes bytes for HBase.
  - `parse_row_key(row_key)`: decodes bytes back into fields.
  - `build_time_range_bounds(symbol, start_ms, end_ms)`: maps `[start_ms, end_ms]` to `(row_start, row_stop)`.

### `src/database/hbase_client.py` & `src/database/table_manager.py`
- **What they do:** Manage HappyBase Thrift connections (`HBaseClient`) and safely create/inspect tables (`TableManager.ensure_table`).
- **Important rule:** `ensure_table` only creates `stock_ticks` if missing—it never deletes existing data on startup.

### `src/ingestion/batch_ingestion.py`, `replay.py`, `ingestion.py`
- **What they do:** Write cleaned ticks to HBase in batches (`ingest_dataframe_to_hbase`), replay historical data in chunks (`replay_dataframe_chunks`), and simulate incremental live ticks (`ingest_synthetic_live_step`).
- **Why required:** Batching reduces Thrift network round-trips, achieving thousands of inserts per second instead of tens.

### `src/database/queries.py`
- **What it does:** Executes real HBase queries (`get_latest_tick`, `get_latest_n_ticks`, `get_ticks_by_time_range`, `query_ticks`, `count_ticks`, `get_symbol_summaries`) and records query latency in milliseconds.
- **How it interacts with HBase:** Opens a Thrift connection, calls `table.scan(...)` with `row_prefix` or `row_start`/`row_stop`, and decodes byte columns into Python dicts/DataFrames.

### `src/analytics/analytics.py`
- **What it does:** Computes `compute_symbol_metrics` (VWAP, avg/min/max, volume, price change, % change), `compute_stock_comparison`, and `compute_time_summary` using Pandas and NumPy.

### `src/benchmarking/ingestion_benchmark.py` & `query_benchmark.py`
- **What they do:** Measure actual HBase write throughput (10k to 1M records and batch-size comparisons) and query latency (average and p95 ms) against real HBase, saving outputs to `results/benchmarks/`.

### `app.py` & `src/dashboard/`
- **What they do:** Provide the 5-tab Streamlit web interface with interactive Plotly charts, HBase query explorer, ingestion controls, and architecture/benchmark views.

---

## 3. Big Data Concepts Explained Simply

1. **What is Big Data?**  
   Datasets that are too large, fast-arriving, or varied for traditional single-table databases to process efficiently (often described by Volume, Velocity, and Variety). Stock market ticks have high **velocity** (thousands of trades per second) and high **volume** (millions of records per day).
2. **Why is HBase suitable for stock tick storage?**  
   HBase is optimized for fast random writes, append-heavy time-series data, sparse columns, and fast lexicographical range scans over billions of rows.
3. **What is NoSQL?**  
   "Not Only SQL" databases store data in non-relational models (key-value, wide-column, document, graph) to trade rigid relational joins for horizontal scalability and write throughput.
4. **What is Apache HBase?**  
   An open-source, distributed, wide-column NoSQL database modeled after Google Bigtable that runs on top of HDFS.
5. **What is HDFS?**  
   Hadoop Distributed File System—a fault-tolerant distributed filesystem designed to store large files across commodity machines using blocks.
6. **How does HBase use HDFS in our deployment?**  
   Our HBase 2.5.10 RegionServer writes Write-Ahead Logs (WALs) and immutable StoreFiles (HFiles) into `hdfs://localhost:9820/hbase-stock-project`, managed by the Hadoop 3.2.4 NameNode and DataNode.
7. **What changes in standalone mode?**  
   In standalone mode (`HBASE_MODE=standalone`), HBase skips HDFS and stores HFiles/WALs on the local filesystem (`data/hbase_local/`) inside a single Java process—useful as a portable fallback.
8. **What are column families?**  
   Physical groups of columns stored together on disk in separate HFiles. We use two families: `info` (market trade values) and `meta` (source/audit metadata).
9. **What are column qualifiers?**  
   Individual column names inside a column family, such as `info:price`, `info:volume`, `meta:exchange`, and `meta:source`.
10. **What is a row key?**  
    The unique primary identifier of a row in HBase, stored as sorted raw bytes. All HBase rows are physically ordered lexicographically by row key.
11. **Why did we choose `<SYMBOL>#<REVERSE_TIMESTAMP>#<TRADE_ID>`?**  
    Grouping by `<SYMBOL>` isolates queries per stock; reversing the timestamp puts newest trades at the top for instant `limit=1` / `limit=N` lookups; appending `<TRADE_ID>` prevents collisions when two trades happen in the same millisecond.
12. **What is row-key hotspotting?**  
    When all incoming writes go to the exact same region (for example, if a row key started solely with an incrementing timestamp), one RegionServer gets overloaded while others sit idle. Prefixing with `<SYMBOL>` distributes writes across multiple stocks.
13. **What is a RegionServer?**  
    The worker daemon in HBase (`HRegionServer`) that serves read/write requests for one or more regions, maintains the in-memory MemStore, and flushes HFiles to HDFS.
14. **What is a region?**  
    A contiguous sorted range of row keys from a table. As a table grows, HBase splits a large region into two smaller regions.
15. **What is batch ingestion?**  
    Grouping many records (e.g., 500 or 1,000 ticks) into a single network/RPC request rather than writing one record per request.
16. **What is continuous replay?**  
    Feeding historical records into HBase in small, timed sequential chunks to simulate a live market feed.
17. **What is throughput?**  
    How many operations or records the system processes per unit of time (measured in **records/second** for ingestion).
18. **What is query latency?**  
    How long a single query takes from request start to response completion (measured in **milliseconds**, including average and p95 latency).
19. **What is VWAP?**  
    Volume-Weighted Average Price: $\text{VWAP} = \frac{\sum (\text{Price}_i \times \text{Volume}_i)}{\sum \text{Volume}_i}$. It measures the average price weighted by how many shares actually traded at each price.
20. **How do HBase scans work?**  
    A scan opens a cursor over sorted row keys. With `row_prefix` or `row_start`/`row_stop`, HBase jumps directly to the first matching key in the MemStore/HFile block index instead of reading every row in the table.
21. **What are the limitations of this project?**  
    Single-machine pseudo-distributed setup (replication factor 1), Python connects through Thrift rather than native Java client APIs, and free Yahoo Finance data provides 1-minute OHLCV bars rather than true Level-1 exchange trade feeds.
22. **How could this system scale in production?**  
    Run multiple HDFS DataNodes and HBase RegionServers across a cluster, pre-split regions with salted symbol keys (`0_AAPL#...`), and stream live exchange feeds through Apache Kafka into HBase.

---

## 4. Viva Preparation: Common Faculty Questions & Answers

**Q1: Why did you choose Apache HBase instead of MySQL or PostgreSQL?**  
*Answer:* Stock market ticks are high-velocity, append-heavy time-series data. Relational databases maintain heavy B-tree indexes and ACID row locks that slow down massive concurrent inserts, whereas HBase uses an LSM-tree (MemStore + sequential HFiles on HDFS) built for fast writes and sorted key-range scans.

**Q2: Why not just store CSV files or SQLite?**  
*Answer:* CSV files have no indexed lookups or concurrent updates, and SQLite is a single-file local database. HBase + HDFS demonstrates real distributed wide-column storage, WAL durability, column-family isolation, and scalable row-key scans.

**Q3: Why do you use Hadoop HDFS underneath HBase?**  
*Answer:* HBase is a database engine that relies on HDFS for durable, block-based storage of its Write-Ahead Logs (WALs) and HFiles. In our project, `hbase.rootdir` points to `hdfs://localhost:9820/hbase-stock-project`.

**Q4: Explain your row key `<SYMBOL>#<REVERSE_TIMESTAMP>#<TRADE_ID>` in 30 seconds.**  
*Answer:* Because HBase sorts rows alphabetically by row key, starting with `<SYMBOL>` keeps each stock's ticks together. Subtracting the millisecond timestamp from `9999999999999` reverses time so the newest tick is always first, allowing `limit=1` to return the latest price immediately. Adding `<TRADE_ID>` keeps multiple trades in the same millisecond unique.

**Q5: What are column families `info` and `meta` and why separate them?**  
*Answer:* Column families are stored in separate physical files in HBase. Keeping hot numeric fields (`price`, `volume`, `timestamp_ms`) in `info` and provenance fields (`source`, `exchange`, `is_synthetic`) in `meta` lets analytical scans read only `info` without loading extra metadata bytes.

**Q6: How is data inserted into HBase from Python?**  
*Answer:* Python uses `happybase` to send batched `Put` mutations over TCP to the HBase Thrift server (port `9091`), which translates them into native Java HBase writes. Batching 500–1,000 rows per call avoids per-row network overhead.

**Q7: How are duplicate records handled?**  
*Answer:* First, `data_cleaner.py` deduplicates rows in memory on `(symbol, timestamp_ms, trade_id)`. Second, because the HBase row key is deterministically constructed from those same three values, re-ingesting an identical tick updates the same key rather than creating a duplicate row.

**Q8: What is the difference between ingestion throughput and query latency?**  
*Answer:* **Throughput** measures volume over time (how many ticks per second we can write, e.g., thousands of records/sec). **Latency** measures responsiveness of one read request (how many milliseconds a query takes, e.g., 5–30 ms).

**Q9: What happens if you close Streamlit or restart HBase?**  
*Answer:* Streamlit is stateless—it never holds the primary dataset in memory and never deletes the table on startup. When HBase restarts, it reloads `stock_ticks` HFiles and WALs from HDFS (`hdfs://localhost:9820/hbase-stock-project`), so all previously ingested ticks remain intact.

**Q10: Did you use real stock ticks or synthetic ticks?**  
*Answer:* We support downloading genuine 1-minute historical OHLCV bars from Yahoo Finance (saved under `datasets/raw/`), and we clearly distinguish those 1-minute bars from individual trade ticks. For intra-minute replay and large-scale 10k–1M benchmarks, we generate realistic synthetic trade ticks explicitly tagged `is_synthetic=True`.
