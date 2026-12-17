# Real-Time Stock Market Tick Data Storage & Query System

**Course:** INT312 – Big Data Fundamentals  
**Primary Database:** Apache HBase `2.5.10-hadoop3`  
**Underlying Storage:** Hadoop `3.2.4` HDFS (`hdfs://localhost:9820/hbase-stock-project`)  
**Backend & Analytics:** Python `3.11.6`, HappyBase, Pandas, NumPy  
**Dashboard:** Streamlit + Plotly  

---

## 1. Project Overview & Problem Statement

Financial markets generate high-velocity, time-ordered trade events ("ticks") containing symbol, trade ID, timestamp, execution price, and traded volume. Traditional relational databases suffer index-update and locking overhead under continuous append-heavy tick ingestion.

This project implements a complete, beginner-friendly **Apache HBase** stock tick storage, ingestion, querying, analytics, benchmarking, and visualization pipeline:

- **Time-series NoSQL storage** in HBase table `stock_ticks` with column families `info` and `meta`.
- **Reverse-timestamp row-key design** (`<SYMBOL>#<REVERSE_TIMESTAMP>#<TRADE_ID>`) for O(1) latest-tick retrieval and bounded time-range scans.
- **Persistent Hadoop HDFS storage** (`hdfs://localhost:9820/hbase-stock-project`), with a configurable **standalone local-filesystem fallback** (`HBASE_MODE=standalone`).
- **Batch & incremental ingestion** supporting genuine Yahoo Finance 1-minute OHLCV historical bars (expanded into labeled intra-minute replay ticks), custom CSV datasets, and synthetic trade tick generation.
- **Interactive 5-tab Streamlit + Plotly dashboard** connected directly to HBase.
- **Reproducible ingestion and query benchmarks** measured against live HBase.

---

## 2. Objectives & Key Features

1. **HBase + HDFS Integration:** Store HBase WALs and HFiles in Hadoop 3.2.4 HDFS without touching unrelated HDFS directories (such as `/hbase`).
2. **Safe Lifecycle Management:** PowerShell scripts detect running processes, enforce Java 8 (`C:\Java\jdk1.8.0_501`), never kill unrelated processes, and preserve stored HBase data across restarts.
3. **Data Provenance Integrity:** Clearly distinguishes genuine 1-minute historical OHLCV bars (`yahoo_finance_1m_ohlcv`) from derived or synthetic trade ticks (`is_synthetic=True`).
4. **Low-Latency Queries:** Latest tick, latest N ticks, time-range scans, price/volume filters, combined filters, multi-symbol queries, and tick counts.
5. **Real Analytics:** Pandas/NumPy calculations for VWAP, average/min/max prices, total volume, price change, percentage change, and time-bucketed OHLC summaries.
6. **Reproducible Benchmarking:** Measures ingestion throughput (10k to 1M records, plus batch-size comparison) and query latency (avg and p95 ms).

---

## 3. Technology Stack

| Layer | Technology |
| :--- | :--- |
| **Database** | Apache HBase `2.5.10-hadoop3` (Thrift Server on port `9091`) |
| **Distributed Storage** | Hadoop `3.2.4` HDFS (`hdfs://localhost:9820/hbase-stock-project`) |
| **Coordination** | Apache ZooKeeper (`HQuorumPeer` on port `2181`) |
| **Java Runtime** | Java 8 (`jdk1.8.0_501`) |
| **Python Environment** | Python `3.11.6` (`.venv`), `happybase==1.2.0`, `thrift==0.16.0` |
| **Analytics** | `pandas`, `numpy` |
| **Dashboard** | `streamlit`, `plotly` |
| **Testing** | `pytest` |

---

## 4. System & HBase Architecture

See [architecture/architecture.md](architecture/architecture.md) for full details and diagrams.

### Implemented Deployment Mode: **HBase 2.5.10 + Hadoop 3.2.4 HDFS**
- Hadoop `NameNode` (`9820` / UI `9870`) and `DataNode` (`9864` / `9866`) manage HDFS storage.
- HBase `HQuorumPeer` (ZooKeeper `2181`), `HMaster` (`16000` / UI `16010`), `HRegionServer` (`16020` / UI `16030`), and `ThriftServer` (`9091` / UI `9096`) run on **Java 8**.
- All table data is persisted under `hdfs://localhost:9820/hbase-stock-project`.

*(Optional Standalone Mode: Change `HBASE_MODE=standalone` in `.env` if HDFS is unavailable; `scripts/start_services.ps1` will automatically switch HBase to local storage under `data/hbase_local/`.)*

### Primary Table Schema (`stock_ticks`)
- **Row Key:** `<SYMBOL>#<REVERSE_TIMESTAMP_13_DIGITS>#<TRADE_ID>`
  - Example: `AAPL#8202495456699#SYN-1797504543300-0000001`
  - `reverse_timestamp = 9999999999999 - timestamp_ms`
- **Column Family `info`:** `symbol`, `trade_id`, `timestamp_ms`, `price`, `volume`
- **Column Family `meta`:** `exchange`, `source`, `is_synthetic`, `record_type`, `ingested_at`

---

## 5. Software Reused vs. Installed

- **Reused Existing Software:**
  - Java 8 (`C:\Java\jdk1.8.0_501`) — explicitly configured in `.env` and `hbase-env.cmd` so Java 25 in global `PATH` is never used by Hadoop/HBase.
  - Hadoop `3.2.4` (`C:\hadoopsetup\hadoop-3.2.4`) — reused with existing HDFS metadata intact (never formatted).
  - Apache HBase `2.5.10-hadoop3` — reused via project-local `HBASE_CONF_DIR` (`data/hbase_conf/`), keeping original installation files unmodified.
  - Python `3.11.6` — used to create the isolated project `.venv`.
- **Installed Inside `.venv`:**
  - `happybase==1.2.0`, `thrift==0.16.0`, `pandas`, `numpy`, `yfinance`, `streamlit`, `plotly`, `python-dotenv`, `pytest`.

---

## 6. Installation & Setup (Windows PowerShell in VS Code)

### Step 1: Open the Project in VS Code
1. Open VS Code -> **File -> Open Folder...** -> select `stock-market-bigdata-v2`.
2. Open a PowerShell terminal in VS Code (**Terminal -> New Terminal**).

### Step 2: Configure Environment & Python Virtual Environment
Run the automated setup script (or run the commands manually below):

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\setup_environment.ps1
```

If `.env` was just created, open `.env` and confirm `HBASE_HOME` points to your extracted `hbase-2.5.10-hadoop3` directory (or place it inside `.\tools\hbase-2.5.10-hadoop3`).

To activate the virtual environment manually in VS Code PowerShell:

```powershell
.\.venv\Scripts\Activate.ps1
```

### Step 3: Start Hadoop HDFS & Apache HBase Services
```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\start_services.ps1
```
What this does:
- Renders portable HBase configs into `data/hbase_conf/` using your project root.
- Sets `JAVA_HOME=C:\Java\jdk1.8.0_501` for the service processes.
- Starts NameNode, DataNode, ZooKeeper, HMaster, RegionServer, and ThriftServer (`9091`) if they are not already running.

### Step 4: Verify Live HBase Connectivity
```powershell
.\.venv\Scripts\python.exe -c "from src.database.hbase_client import HBaseClient; print(HBaseClient().check_connection())"
```
Expected output: `'connected': True`, `'port': 9091`, `'mode': 'hdfs'`.

---

## 7. Running Ingestion, Dashboard, Benchmarks & Tests

### Ingest Initial Dataset
Downloads genuine 1-minute Yahoo Finance OHLCV bars (when online) and expands them into labeled intra-minute replay ticks, or falls back to synthetic ticks:
```powershell
.\.venv\Scripts\python.exe -m src.ingestion.ingestion --mode initial --count 3000
```

Append incremental synthetic ticks without deleting existing data:
```powershell
.\.venv\Scripts\python.exe -m src.ingestion.ingestion --mode synthetic --count 500
```

### Launch the Streamlit Dashboard
Either run the one-command launcher (starts services + verifies HBase + opens dashboard):
```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\start_project.ps1
```
Or launch Streamlit directly when services are already running:
```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py --server.port 8501
```
Open **http://localhost:8501** in your browser.

### Run Automated Tests (`pytest`)
Includes unit tests and live HBase integration tests:
```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

### Run Reproducible Benchmarks
```powershell
# Ingestion throughput benchmark (10k, 100k, 500k, 1M + batch-size comparison)
.\.venv\Scripts\python.exe -m src.benchmarking.ingestion_benchmark

# Query latency benchmark (latest 1, latest 100, time-range, filters, multi-symbol)
.\.venv\Scripts\python.exe -m src.benchmarking.query_benchmark --iterations 10
```

### Stop Project Services Safely
```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\stop_services.ps1
```

### Deploying to Streamlit Community Cloud (`share.streamlit.io`)
1. Connect your GitHub repository in [Streamlit Community Cloud](https://share.streamlit.io/).
2. Set **Main file path** to `app.py` and **Python version** to `3.11`.
3. Under **Advanced settings -> Secrets**, configure your externally reachable HBase Thrift endpoint:
   ```toml
   HBASE_HOST = "your-public-hbase-thrift-host"
   HBASE_THRIFT_PORT = "9091"
   HBASE_MODE = "hdfs"
   HBASE_TABLE_NAME = "stock_ticks"
   ```
> **Note:** Streamlit Community Cloud runs Python only (it does not host Java, Hadoop HDFS, or Apache HBase). If `HBASE_HOST` points to `localhost` or an unreachable host, the cloud dashboard will display `HBase Offline`. For live demos backed by your local HBase + HDFS cluster, run `start_project.ps1` locally on `http://localhost:8501`.

---

## 8. Query Examples (Python API)

```python
from src.database.queries import StockTickQueryService

qs = StockTickQueryService()

# 1. Latest single tick for AAPL
latest, latency_ms = qs.get_latest_tick("AAPL")

# 2. Latest 50 ticks for MSFT
df_recent, latency_ms = qs.get_latest_n_ticks("MSFT", n=50)

# 3. Filtered multi-symbol query
df_filtered, latency_ms = qs.query_ticks(
    symbols=["AAPL", "NVDA"],
    min_price=100.0,
    min_volume=50,
    limit=200,
)
```

---

## 9. Measured Benchmark Results (Actual HBase 2.5.10 + HDFS)

*All benchmarks below were executed directly against Apache HBase `2.5.10-hadoop3` backed by Hadoop `3.2.4` HDFS via Thrift (`localhost:9091`).*

### Ingestion Throughput (`batch_size=1000`)

| Dataset Size | Status | Succeeded | Failed | Duration (s) | Throughput (rec/s) |
| ---: | :--- | ---: | ---: | ---: | ---: |
| 10,000 | Completed | 10,000 | 0 | 0.7463 | 13,398.97 |
| 100,000 | Completed | 100,000 | 0 | 6.6351 | 15,071.40 |
| 500,000 | Completed | 500,000 | 0 | 33.9125 | 14,743.83 |
| 1,000,000 | Completed | 1,000,000 | 0 | 128.9950 | 7,752.24 |

### Batch Size Comparison (10,000 Records)

| Batch Size | Duration (s) | Throughput (rec/s) |
| ---: | ---: | ---: |
| 100 | 1.1052 | 9,048.30 |
| 500 | 0.6664 | 15,004.94 |
| 2,000 | 0.4696 | 21,295.29 |

### Query Latency (10 Iterations per Query Type on `stock_ticks`)

| Query Type | Rows Returned | Avg Latency (ms) | p95 Latency (ms) |
| :--- | ---: | ---: | ---: |
| Latest 1 Tick (`AAPL`) | 1 | 26.93 | 33.10 |
| Latest 100 Ticks (`AAPL`) | 100 | 29.96 | 33.36 |
| Time-Range Scan (`AAPL`) | 200 | 45.90 | 52.37 |
| Price & Volume Filter (`AAPL`) | 200 | 216.18 | 229.69 |
| Multi-Symbol Query (3 Stocks) | 300 | 174.65 | 202.41 |

---

## 10. Directory Structure

```text
stock-market-bigdata-v2/
├── app.py
├── requirements.txt
├── .env.example
├── .gitignore
├── README.md
├── PROJECT_EXPLANATION.md
├── architecture/
│   └── architecture.md
├── config/
│   ├── settings.py
│   ├── hbase_config.py
│   └── hbase/
│       ├── core-site.xml
│       ├── hdfs-site.xml
│       ├── hbase-env.template.cmd
│       ├── hbase-site.template.xml
│       ├── log4j2.properties
│       └── regionservers
├── src/
│   ├── analytics/analytics.py
│   ├── benchmarking/
│   │   ├── ingestion_benchmark.py
│   │   └── query_benchmark.py
│   ├── dashboard/
│   │   ├── charts.py
│   │   └── components.py
│   ├── data/
│   │   ├── data_cleaner.py
│   │   ├── data_generator.py
│   │   └── dataset_loader.py
│   ├── database/
│   │   ├── hbase_client.py
│   │   ├── queries.py
│   │   ├── row_key.py
│   │   └── table_manager.py
│   ├── ingestion/
│   │   ├── batch_ingestion.py
│   │   ├── ingestion.py
│   │   └── replay.py
│   └── utils/
│       ├── logger.py
│       └── validators.py
├── datasets/
│   ├── raw/
│   └── processed/
├── results/
│   └── benchmarks/
├── scripts/
│   ├── setup_environment.ps1
│   ├── start_services.ps1
│   ├── stop_services.ps1
│   └── start_project.ps1
├── tests/
│   ├── test_analytics.py
│   ├── test_data_cleaning.py
│   ├── test_ingestion.py
│   ├── test_queries.py
│   └── test_row_key.py
└── tools/
```

---

## 11. Known Limitations

1. **Single-Node Pseudo-Distributed Deployment:** HDFS replication is `1` and all daemons run on `localhost`.
2. **Thrift Bridge Overhead:** Python communicates via HappyBase over Thrift (`9091`), which adds serialization overhead compared to a native JVM HBase client.
3. **Free Market Data Granularity:** Free Yahoo Finance provides 1-minute historical OHLCV bars rather than true exchange trade-by-trade ticks; intra-minute ticks are synthetically expanded and explicitly labeled `is_synthetic=True`.
