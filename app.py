"""
Streamlit Dashboard for the Real-Time Stock Market Tick Data Storage & Query System.

Run with:
    streamlit run app.py
"""

from datetime import datetime, timedelta, timezone
import pandas as pd
import streamlit as st

from config.hbase_config import get_hbase_config
from config.settings import DEFAULT_SYMBOLS
from src.analytics.analytics import (
    compute_stock_comparison,
    compute_symbol_metrics,
    compute_time_summary,
)
from src.data.dataset_loader import load_csv_dataset
from src.database.hbase_client import HBaseClient
from src.database.queries import StockTickQueryService
from src.database.table_manager import TableManager
from src.ingestion.batch_ingestion import ingest_dataframe_to_hbase, load_ingestion_history
from src.ingestion.ingestion import run_incremental_synthetic_ingestion, run_initial_ingestion
from src.ingestion.replay import ingest_synthetic_live_step
from src.dashboard.charts import (
    create_benchmark_throughput_chart,
    create_multi_stock_comparison_chart,
    create_overview_volume_vwap_chart,
    create_price_volume_chart,
    create_query_latency_chart,
)
from src.dashboard.components import (
    init_session_metrics,
    inject_custom_css,
    load_benchmark_json,
    record_query_metric,
    render_connection_banner,
    render_hero_header,
)

st.set_page_config(
    page_title="Stock Market Tick Data | Apache HBase",
    page_icon="📈",
    layout="wide",
)

init_session_metrics()
inject_custom_css()

cfg = get_hbase_config()
client = HBaseClient(cfg)
table_mgr = TableManager(client, cfg)
query_svc = StockTickQueryService(client, cfg)

render_hero_header(cfg.mode, cfg.table_name)

# Check live HBase connectivity
conn_status = client.check_connection()
render_connection_banner(conn_status)

st.sidebar.markdown("---")
st.sidebar.subheader("Quick Controls")
if st.sidebar.button("Refresh Dashboard Data"):
    st.rerun()

if not conn_status["connected"]:
    st.error(
        "Cannot connect to the Apache HBase Thrift server. "
        "Please start the services first using `scripts\\start_services.ps1` and then click Refresh."
    )
    st.code(
        ".\\scripts\\start_services.ps1\n"
        "streamlit run app.py --server.port 8501",
        language="powershell",
    )
    st.stop()

# Ensure the primary `stock_ticks` table exists without deleting or altering stored rows
try:
    table_mgr.ensure_table(cfg.table_name)
except Exception as exc:
    st.error(f"Failed verifying HBase table '{cfg.table_name}': {exc}")
    st.stop()

tabs = st.tabs(
    [
        "A. Market Overview",
        "B. Stock Deep-Dive & Charts",
        "C. HBase Query Explorer",
        "D. Ingestion & Monitoring",
        "E. Benchmarks & Architecture",
    ]
)

# ==============================================================================
# TAB A: MARKET OVERVIEW
# ==============================================================================
with tabs[0]:
    st.header("Market Overview (Live from HBase)")

    with st.spinner("Querying Apache HBase for market summary..."):
        available_symbols, sym_lat = query_svc.get_available_symbols(DEFAULT_SYMBOLS)
        record_query_metric("get_available_symbols", sym_lat, len(available_symbols))

        summaries, sum_lat = query_svc.get_symbol_summaries(available_symbols)
        record_query_metric("get_symbol_summaries", sum_lat, len(summaries))

    ingestion_history = load_ingestion_history()
    total_stored_ticks = sum(item["tick_count"] for item in summaries)

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Active Symbols in HBase", len(available_symbols))
    col2.metric("Total Stored Ticks", f"{total_stored_ticks:,}")
    col3.metric("Overview Query Latency", f"{sum_lat:.1f} ms")
    if ingestion_history:
        last_run = ingestion_history[-1]
        col4.metric(
            "Latest Ingestion Run",
            f"{last_run.get('succeeded', 0):,} ticks",
            f"{last_run.get('throughput_rps', 0):,.0f} rec/s",
        )
    else:
        col4.metric("Latest Ingestion Run", "None recorded")

    if not summaries:
        st.info(
            "The `stock_ticks` table in HBase is currently empty. "
            "Open **Tab D (Ingestion & Monitoring)** to ingest initial historical/synthetic ticks, "
            "or run `python -m src.ingestion.ingestion --mode initial`."
        )
    else:
        st.subheader("Latest Stock Prices & Tick Counts")
        price_cols = st.columns(min(6, max(1, len(summaries))))
        for idx, item in enumerate(summaries):
            with price_cols[idx % len(price_cols)]:
                st.metric(
                    label=f"{item['symbol']} ({item['exchange']})",
                    value=f"${item['latest_price']:,.2f}",
                    delta=f"{item['tick_count']:,} ticks",
                )

        # Fetch recent window per symbol to compute VWAP & price change
        with st.spinner("Computing Pandas/NumPy stock summaries from HBase records..."):
            recent_df, rec_lat = query_svc.query_ticks(
                symbols=available_symbols,
                limit=min(3000, max(500, len(available_symbols) * 400)),
            )
            record_query_metric("overview_recent_window", rec_lat, len(recent_df))

        comparison_df = compute_stock_comparison(recent_df)
        summary_df = pd.DataFrame(summaries).merge(
            comparison_df, on="symbol", how="left", suffixes=("", "_window")
        )
        st.plotly_chart(create_overview_volume_vwap_chart(summary_df), width="stretch")
        st.subheader("Stock-Wise Analytics Summary (Recent Window in HBase)")
        display_cols = [
            "symbol",
            "latest_price",
            "avg_price",
            "vwap",
            "min_price",
            "max_price",
            "price_change",
            "pct_change",
            "total_volume",
            "tick_count",
            "latest_timestamp",
        ]
        existing_display_cols = [c for c in display_cols if c in summary_df.columns]
        st.dataframe(summary_df[existing_display_cols], width="stretch", hide_index=True)

# ==============================================================================
# TAB B: STOCK DEEP-DIVE AND CHARTS
# ==============================================================================
with tabs[1]:
    st.header("Stock Deep-Dive & Interactive Charts")

    symbol_choices = available_symbols if available_symbols else DEFAULT_SYMBOLS
    c1, c2, c3 = st.columns([2, 2, 1])
    selected_symbol = c1.selectbox("Select Stock Symbol", options=symbol_choices, index=0)
    tick_limit = c2.slider("Max Recent Ticks to Load", min_value=50, max_value=2000, value=400, step=50)
    bucket_freq = c3.selectbox("Summary Interval", options=["10s", "1min", "5min", "15min"], index=1)

    with st.spinner(f"Scanning HBase for {selected_symbol} ticks..."):
        sym_df, sym_q_lat = query_svc.get_latest_n_ticks(selected_symbol, n=tick_limit)
        record_query_metric(f"deep_dive_{selected_symbol}", sym_q_lat, len(sym_df))

    if sym_df.empty:
        st.warning(f"No tick records currently stored in HBase for `{selected_symbol}`.")
    else:
        min_dt = pd.to_datetime(sym_df["timestamp_ms"].min(), unit="ms", utc=True).to_pydatetime()
        max_dt = pd.to_datetime(sym_df["timestamp_ms"].max(), unit="ms", utc=True).to_pydatetime()

        st.caption(
            f"Loaded {len(sym_df):,} ticks from HBase in **{sym_q_lat:.2f} ms** "
            f"| Window: `{min_dt.strftime('%Y-%m-%d %H:%M:%S')} UTC` to `{max_dt.strftime('%Y-%m-%d %H:%M:%S')} UTC`"
        )

        # Optional time-range filter within the symbol
        use_date_filter = st.checkbox("Filter by specific UTC date/time range", value=False)
        active_df = sym_df
        if use_date_filter:
            d1, d2 = st.columns(2)
            start_d = d1.date_input("Start Date (UTC)", value=min_dt.date())
            end_d = d2.date_input("End Date (UTC)", value=max_dt.date())
            t1, t2 = st.columns(2)
            start_t = t1.time_input("Start Time (UTC)", value=min_dt.time().replace(microsecond=0))
            end_t = t2.time_input("End Time (UTC)", value=max_dt.time().replace(microsecond=0))

            start_ms = int(datetime.combine(start_d, start_t, tzinfo=timezone.utc).timestamp() * 1000)
            end_ms = int(datetime.combine(end_d, end_t, tzinfo=timezone.utc).timestamp() * 1000)
            if start_ms <= end_ms:
                active_df, rng_lat = query_svc.get_ticks_by_time_range(
                    selected_symbol, start_ms=start_ms, end_ms=end_ms, limit=tick_limit
                )
                record_query_metric(f"time_range_{selected_symbol}", rng_lat, len(active_df))
                st.caption(f"HBase time-range scan returned {len(active_df)} rows in {rng_lat:.2f} ms.")
            else:
                st.error("Start timestamp must be earlier than or equal to End timestamp.")

        if active_df.empty:
            st.warning("No ticks matched the selected date/time range.")
        else:
            metrics = compute_symbol_metrics(active_df)
            m1, m2, m3, m4, m5 = st.columns(5)
            m1.metric("Latest Price", f"${metrics['latest_price']:,.2f}", f"{metrics['pct_change']:+.2f}%")
            m2.metric("VWAP", f"${metrics['vwap']:,.2f}")
            m3.metric("Average Price", f"${metrics['avg_price']:,.2f}")
            m4.metric("Min / Max", f"${metrics['min_price']:,.2f} / ${metrics['max_price']:,.2f}")
            m5.metric("Total Volume", f"{metrics['total_volume']:,}")

            st.plotly_chart(
                create_price_volume_chart(active_df, selected_symbol),
                width="stretch",
            )

            col_left, col_right = st.columns(2)
            with col_left:
                st.subheader(f"Time-Bucketed Summary ({bucket_freq})")
                bucket_df = compute_time_summary(active_df, freq=bucket_freq)
                st.dataframe(bucket_df, width="stretch", hide_index=True)

            with col_right:
                st.subheader("Individual Tick Records (from HBase)")
                st.dataframe(
                    active_df[
                        ["row_key", "timestamp_str", "price", "volume", "source", "is_synthetic"]
                    ].head(100),
                    width="stretch",
                    hide_index=True,
                )

    # Multi-stock comparison
    st.markdown("---")
    st.subheader("Compare Multiple Stocks")
    compare_syms = st.multiselect(
        "Select Stocks to Compare",
        options=symbol_choices,
        default=symbol_choices[: min(3, len(symbol_choices))],
    )
    if compare_syms:
        cmp_df, cmp_lat = query_svc.query_ticks(symbols=compare_syms, limit=min(1500, 300 * len(compare_syms)))
        record_query_metric("multi_stock_compare", cmp_lat, len(cmp_df))
        if not cmp_df.empty:
            st.plotly_chart(create_multi_stock_comparison_chart(cmp_df), width="stretch")
        else:
            st.info("No stored ticks found for the selected comparison symbols.")

# ==============================================================================
# TAB C: HBASE QUERY EXPLORER
# ==============================================================================
with tabs[2]:
    st.header("HBase Query Explorer")
    st.write(
        "Query Apache HBase directly using row-key prefixes (`symbol#`), "
        "reverse-timestamp bounds (`row_start` / `row_stop`), and price/volume filters."
    )

    with st.form("hbase_query_form"):
        qf1, qf2, qf3 = st.columns(3)
        q_symbols = qf1.multiselect(
            "Stock Symbols (empty = all)",
            options=DEFAULT_SYMBOLS,
            default=[available_symbols[0]] if available_symbols else ["AAPL"],
        )
        q_limit = qf2.number_input("Max Records", min_value=1, max_value=5000, value=200, step=50)
        q_use_time = qf3.checkbox("Enable Timestamp Range Filter", value=False)

        now_utc = datetime.now(timezone.utc)
        default_start = now_utc - timedelta(days=7)

        tcol1, tcol2, tcol3, tcol4 = st.columns(4)
        q_start_date = tcol1.date_input("Start Date (UTC)", value=default_start.date())
        q_start_time = tcol2.time_input("Start Time (UTC)", value=default_start.time().replace(microsecond=0))
        q_end_date = tcol3.date_input("End Date (UTC)", value=now_utc.date())
        q_end_time = tcol4.time_input("End Time (UTC)", value=now_utc.time().replace(microsecond=0))

        p1, p2, v1, v2 = st.columns(4)
        q_min_price = p1.number_input("Min Price ($)", min_value=0.0, value=0.0, step=1.0)
        q_max_price = p2.number_input("Max Price ($, 0 = no limit)", min_value=0.0, value=0.0, step=1.0)
        q_min_vol = v1.number_input("Min Volume", min_value=0, value=0, step=10)
        q_max_vol = v2.number_input("Max Volume (0 = no limit)", min_value=0, value=0, step=10)

        submitted = st.form_submit_button("Execute HBase Query", type="primary")

    if submitted:
        start_ms = None
        end_ms = None
        if q_use_time:
            start_ms = int(datetime.combine(q_start_date, q_start_time, tzinfo=timezone.utc).timestamp() * 1000)
            end_ms = int(datetime.combine(q_end_date, q_end_time, tzinfo=timezone.utc).timestamp() * 1000)

        if start_ms is not None and end_ms is not None and start_ms > end_ms:
            st.error("Start timestamp cannot be after End timestamp.")
        else:
            with st.spinner("Scanning Apache HBase..."):
                q_df, q_lat = query_svc.query_ticks(
                    symbols=q_symbols if q_symbols else None,
                    start_ms=start_ms,
                    end_ms=end_ms,
                    min_price=q_min_price if q_min_price > 0 else None,
                    max_price=q_max_price if q_max_price > 0 else None,
                    min_volume=int(q_min_vol) if q_min_vol > 0 else None,
                    max_volume=int(q_max_vol) if q_max_vol > 0 else None,
                    limit=int(q_limit),
                )
                record_query_metric("explorer_query", q_lat, len(q_df))

            st.success(f"Retrieved **{len(q_df):,}** records from HBase in **{q_lat:.2f} ms**.")
            if not q_df.empty:
                st.dataframe(
                    q_df[
                        [
                            "row_key",
                            "symbol",
                            "trade_id",
                            "timestamp_str",
                            "price",
                            "volume",
                            "exchange",
                            "source",
                            "is_synthetic",
                        ]
                    ],
                    width="stretch",
                    hide_index=True,
                )
            else:
                st.info("No records matched the specified HBase filters.")

# ==============================================================================
# TAB D: INGESTION AND MONITORING
# ==============================================================================
with tabs[3]:
    st.header("Data Ingestion & Pipeline Monitoring")
    st.write(
        "All ingestion actions append or upsert ticks safely into `stock_ticks` "
        "without erasing previously stored records."
    )

    ing_col1, ing_col2, ing_col3 = st.columns(3)

    with ing_col1:
        st.subheader("1. Initial / Batch Dataset Load")
        use_yf = st.checkbox("Try Yahoo Finance 1-min OHLCV first", value=True)
        init_count = st.number_input("Fallback Synthetic Tick Count", min_value=100, max_value=50000, value=3000, step=500)
        batch_sz = st.number_input("Batch Size", min_value=50, max_value=5000, value=500, step=100)
        if st.button("Run Initial Dataset Ingestion"):
            with st.spinner("Ingesting dataset into Apache HBase..."):
                res = run_initial_ingestion(
                    prefer_yfinance=use_yf,
                    synthetic_count=int(init_count),
                    batch_size=int(batch_sz),
                )
            st.success(
                f"Ingested **{res['succeeded']:,}** ticks in **{res['duration_sec']:.3f} s** "
                f"(**{res['throughput_rps']:,.1f} rec/s**). {res.get('dataset_description', '')}"
            )

    with ing_col2:
        st.subheader("2. Incremental / Live Tick Replay")
        inc_count = st.number_input("Incremental Synthetic Ticks", min_value=10, max_value=10000, value=300, step=50)
        if st.button("Append Incremental Synthetic Batch"):
            with st.spinner("Appending incremental ticks to HBase..."):
                res = run_incremental_synthetic_ingestion(count=int(inc_count), batch_size=int(batch_sz))
            st.success(
                f"Appended **{res['succeeded']:,}** ticks in **{res['duration_sec']:.3f} s** "
                f"(**{res['throughput_rps']:,.1f} rec/s**)."
            )

        if st.button("Simulate 1 Real-Time Tick Step (+12 ticks)"):
            res = ingest_synthetic_live_step(
                symbols=DEFAULT_SYMBOLS,
                last_prices=st.session_state["live_prices"],
                ticks_per_batch=12,
            )
            st.session_state["live_prices"] = res.get("latest_prices", {})
            st.success(f"Live step ingested {res['succeeded']} ticks in {res['duration_sec']:.4f} s.")

    with ing_col3:
        st.subheader("3. Upload & Ingest CSV Dataset")
        uploaded_csv = st.file_uploader("Upload Stock CSV", type=["csv"])
        if uploaded_csv is not None:
            csv_df = pd.read_csv(uploaded_csv)
            st.write(f"Preview ({len(csv_df)} rows):", csv_df.head(5))
            if st.button("Ingest Uploaded CSV into HBase"):
                with st.spinner("Cleaning and writing CSV ticks to HBase..."):
                    res = ingest_dataframe_to_hbase(
                        csv_df,
                        batch_size=int(batch_sz),
                        clean_first=True,
                        run_label=f"csv_upload:{uploaded_csv.name}",
                    )
                st.success(
                    f"CSV ingestion complete: {res['succeeded']} succeeded, "
                    f"{res['failed']} failed, {res['dropped_duplicates']} duplicates skipped."
                )

    st.markdown("---")
    st.subheader("Measured Ingestion & Query Monitoring")

    history = load_ingestion_history()
    total_ingested = sum(h.get("succeeded", 0) for h in history)
    total_failed = sum(h.get("failed", 0) for h in history)
    avg_tp = (
        sum(h.get("throughput_rps", 0) for h in history) / len(history)
        if history
        else 0.0
    )
    q_logs = st.session_state.get("query_metrics", [])
    avg_q_lat = sum(q["latency_ms"] for q in q_logs) / len(q_logs) if q_logs else 0.0

    mon1, mon2, mon3, mon4, mon5 = st.columns(5)
    mon1.metric("Recorded Ingestion Runs", len(history))
    mon2.metric("Total Succeeded Inserts", f"{total_ingested:,}")
    mon3.metric("Total Failed Inserts", f"{total_failed:,}")
    mon4.metric("Avg Ingestion Throughput", f"{avg_tp:,.1f} rec/s")
    mon5.metric("Session Query Count / Avg", f"{len(q_logs)} / {avg_q_lat:.1f} ms")

    if history:
        st.write("**Recent Ingestion Runs (Saved History)**")
        hist_df = pd.DataFrame(history).iloc[::-1]
        st.dataframe(hist_df, width="stretch", hide_index=True)

    if q_logs:
        st.write("**Current Session Query Latencies**")
        st.dataframe(pd.DataFrame(q_logs).iloc[::-1], width="stretch", hide_index=True)

    with st.expander("Inspect HBase Table Schema (`stock_ticks`)"):
        st.json(table_mgr.get_table_schema(cfg.table_name))

# ==============================================================================
# TAB E: BENCHMARKS AND ARCHITECTURE
# ==============================================================================
with tabs[4]:
    st.header("Performance Benchmarks & System Architecture")

    ing_bench = load_benchmark_json("ingestion_benchmark_results.json")
    qry_bench = load_benchmark_json("query_benchmark_results.json")

    bcol1, bcol2 = st.columns(2)
    with bcol1:
        st.subheader("Ingestion Throughput Benchmarks")
        if ing_bench and ing_bench.get("scale_benchmarks"):
            scale_df = pd.DataFrame(ing_bench["scale_benchmarks"])
            st.plotly_chart(create_benchmark_throughput_chart(scale_df), width="stretch")
            st.dataframe(scale_df, width="stretch", hide_index=True)
            if ing_bench.get("batch_size_comparison"):
                st.write("**Batch Size Comparison (10,000 ticks)**")
                st.dataframe(
                    pd.DataFrame(ing_bench["batch_size_comparison"]),
                    width="stretch",
                    hide_index=True,
                )
        else:
            st.info(
                "No saved ingestion benchmark results found yet. Run:\n\n"
                "`python -m src.benchmarking.ingestion_benchmark`"
            )

    with bcol2:
        st.subheader("Query Latency Benchmarks")
        if qry_bench and qry_bench.get("query_benchmarks"):
            q_bench_df = pd.DataFrame(qry_bench["query_benchmarks"])
            st.plotly_chart(create_query_latency_chart(q_bench_df), width="stretch")
            st.dataframe(q_bench_df, width="stretch", hide_index=True)
            st.caption(
                f"Measured against table `{qry_bench.get('table_name')}` "
                f"({qry_bench.get('approx_rows_in_table', 0):,} rows, "
                f"{qry_bench.get('iterations_per_query')} iterations per query)."
            )
        else:
            st.info(
                "No saved query benchmark results found yet. Run:\n\n"
                "`python -m src.benchmarking.query_benchmark`"
            )

    st.markdown("---")
    st.subheader("Deployed Big Data Architecture")
    storage_desc = (
        f"**Hadoop 3.2.4 HDFS** (`{cfg.hdfs_hbase_root}`)"
        if cfg.mode == "hdfs"
        else "**Local Filesystem** (`data/hbase_local`, Standalone Mode)"
    )
    st.markdown(
        f"""
- **Database Engine:** Apache HBase `2.5.10-hadoop3` (Java 8 runtime)
- **Underlying Storage:** {storage_desc}
- **Client Transport:** Python `happybase` -> Apache HBase Thrift Server (`{cfg.host}:{cfg.thrift_port}`)
- **Primary Table:** `{cfg.table_name}`
- **Column Families:**
  - `info`: Core market tick fields (`symbol`, `trade_id`, `timestamp_ms`, `price`, `volume`)
  - `meta`: Provenance & audit fields (`exchange`, `source`, `is_synthetic`, `record_type`, `ingested_at`)
- **Row-Key Design:** `<SYMBOL>#<REVERSE_TIMESTAMP_13_DIGITS>#<TRADE_ID>`
  - Example: `AAPL#8202495456699#SYN-1797504543300-0000001`
  - **Why reverse timestamps?** HBase sorts rows lexicographically by row key. Storing `9999999999999 - timestamp_ms` places the **newest tick first** under each `<SYMBOL>#` prefix, enabling O(1) latest-tick lookup and fast bounded time-range scans without full table scans.
- **Ingestion vs. Latency:** Batch ingestion maximizes **throughput (records/sec)** by amortizing RPC overhead across 500–1000 rows per Thrift batch, whereas HBase row-key prefix scans minimize **query latency (ms)** for single-stock and time-window reads.
        """
    )
