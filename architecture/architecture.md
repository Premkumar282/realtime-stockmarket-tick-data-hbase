# System Architecture – Real-Time Stock Market Tick Data Storage & Query System

## 1. Deployed Architecture Overview

This project uses the **preferred distributed-storage architecture**:

- **Primary Database:** Apache HBase `2.5.10-hadoop3`
- **Underlying Persistent Storage:** Hadoop `3.2.4` HDFS (`hdfs://localhost:9820/hbase-stock-project`)
- **Coordination:** Apache ZooKeeper (HBase-managed `HQuorumPeer` on port `2181`)
- **Python Connectivity:** Apache HBase Thrift Server (`localhost:9091`) accessed via `happybase==1.2.0`
- **Runtime:** Java 8 (`C:\Java\jdk1.8.0_501`) and Python `3.11.6` (`.venv`)
- **Analytics & UI:** Pandas, NumPy, Plotly, and Streamlit (`localhost:8501`)

> **Standalone Fallback Support:** If HDFS is unavailable on another machine, setting `HBASE_MODE=standalone` in `.env` configures `scripts/start_services.ps1` to launch HBase in standalone mode backed by `data/hbase_local/` on the local filesystem without modifying application code.

---

## 2. End-to-End Data Flow

```mermaid
flowchart LR
    A["Market Data Sources\n(Yahoo Finance 1-min OHLCV / Synthetic Tick Generator / CSV)"] --> B["Data Cleaning & Validation\n(src/data/data_cleaner.py)"]
    B --> C["Batch Ingestion Pipeline\n(src/ingestion/batch_ingestion.py)"]
    C -->|"Thrift RPC Batches\n(port 9091)"| D["HBase Thrift Server"]
    D --> E["HBase RegionServer (16020)\n& HMaster (16000)"]
    E -->|"HFiles & WALs"| F["Hadoop 3.2.4 HDFS\n(hdfs://localhost:9820/hbase-stock-project)"]
    E -->|"Coordination"| G["ZooKeeper (2181)"]
    E -->|"Prefix & Range Scans"| H["Query & Analytics Layer\n(src/database/queries.py + src/analytics/analytics.py)"]
    H --> I["Streamlit + Plotly Dashboard\n(app.py, port 8501)"]
```

---

## 3. HBase Table & Row-Key Design

### Primary Table: `stock_ticks`

| Component | Details | Purpose |
| :--- | :--- | :--- |
| **Table Name** | `stock_ticks` | Persistent source of truth for all stock ticks |
| **Column Family `info`** | `symbol`, `trade_id`, `timestamp_ms`, `price`, `volume` | Hot market trade fields queried for prices, charts, and VWAP |
| **Column Family `meta`** | `exchange`, `source`, `is_synthetic`, `record_type`, `ingested_at` | Data provenance, audit trail, and genuine-vs-synthetic labeling |

### Row-Key Structure

```
<SYMBOL>#<REVERSE_TIMESTAMP_13_DIGITS>#<TRADE_ID>
```

Example:
```
AAPL#8202495456699#SYN-1797504543300-0000001
```

Where:
`reverse_timestamp = 9999999999999 - timestamp_ms` (zero-padded to 13 digits).

### Why This Design Works

1. **Prefix Grouping (`<SYMBOL>#`):** All ticks for a given stock are stored contiguously in HBase, so single-stock queries scan only that stock's key range.
2. **Newest-First Ordering (`reverse_timestamp`):** Subtracting `timestamp_ms` from `9999999999999` ensures newer timestamps have smaller ASCII keys. Retrieving the **latest tick** (`limit=1`) or **latest N ticks** (`limit=N`) reads only the first `N` rows under `<SYMBOL>#`.
3. **Bounded Time-Range Scans:** A query for `[start_ms, end_ms]` maps directly to `row_start = <SYMBOL>#rev(end_ms)#` and `row_stop = <SYMBOL>#rev(start_ms - 1)`.
4. **Millisecond Collision Safety (`#<TRADE_ID>`):** Appending the unique `trade_id` guarantees multiple trades inside the same millisecond do not overwrite each other.
5. **Hotspotting Consideration:** Prefixing by `<SYMBOL>` spreads writes across multiple stock symbols, though a single extremely active stock (e.g., `NVDA` or `AAPL`) will still write to the top of its own symbol partition. In multi-node production clusters, salt prefixes (`0_AAPL#...`, `1_AAPL#...`) or pre-split region boundaries per symbol can distribute load across multiple RegionServers.

---

## 4. HDFS vs. Standalone Storage Architecture

| Aspect | HDFS Mode (`HBASE_MODE=hdfs`, Active) | Standalone Mode (`HBASE_MODE=standalone`, Fallback) |
| :--- | :--- | :--- |
| **Root Directory** | `hdfs://localhost:9820/hbase-stock-project` | `file:///.../data/hbase_local` |
| **Processes** | NameNode, DataNode, ZooKeeper, HMaster, RegionServer, ThriftServer | HMaster (embedded ZK + RS), ThriftServer |
| **WAL & HFile Storage** | Distributed blocks managed by HDFS NameNode & DataNode | Local Windows filesystem |
| **When Used** | Default verified deployment on this machine | Portable fallback when Hadoop HDFS is not running |
