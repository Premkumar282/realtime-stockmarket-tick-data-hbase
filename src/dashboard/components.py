"""
Reusable Streamlit UI helper components for theme styling, status badges,
session metrics, and reading saved benchmark files.
"""

import json
from pathlib import Path
from typing import Optional
import streamlit as st

from config.settings import BENCHMARKS_DIR


def inject_custom_css() -> None:
    """Apply clean, modern CSS styling for metric cards, tabs, headers, and tables."""
    st.markdown(
        """
        <style>
        /* Page container spacing */
        .block-container {
            padding-top: 1.5rem;
            padding-bottom: 2.5rem;
        }

        /* Hero banner */
        .hero-banner {
            background: linear-gradient(135deg, #0F172A 0%, #1E3A8A 60%, #2563EB 100%);
            color: #F8FAFC;
            padding: 1.4rem 1.75rem;
            border-radius: 14px;
            margin-bottom: 1.25rem;
            box-shadow: 0 8px 24px rgba(15, 23, 42, 0.12);
        }
        .hero-badge {
            display: inline-block;
            background: rgba(255, 255, 255, 0.14);
            border: 1px solid rgba(255, 255, 255, 0.24);
            color: #E2E8F0;
            font-size: 0.78rem;
            font-weight: 600;
            letter-spacing: 0.04em;
            padding: 0.2rem 0.65rem;
            border-radius: 999px;
            margin-bottom: 0.55rem;
        }
        .hero-title {
            font-size: 1.75rem;
            font-weight: 700;
            margin: 0;
            line-height: 1.25;
            color: #FFFFFF;
        }
        .hero-subtitle {
            font-size: 0.95rem;
            color: #CBD5E1;
            margin-top: 0.35rem;
            margin-bottom: 0;
        }

        /* Metric cards */
        [data-testid="stMetric"] {
            background-color: #FFFFFF;
            border: 1px solid #E2E8F0;
            border-radius: 12px;
            padding: 0.9rem 1rem;
            box-shadow: 0 2px 8px rgba(15, 23, 42, 0.04);
        }
        [data-testid="stMetricLabel"] {
            font-size: 0.82rem;
            font-weight: 600;
            color: #475569;
        }
        [data-testid="stMetricValue"] {
            font-size: 1.55rem;
            font-weight: 700;
            color: #0F172A;
        }

        /* Tabs styling */
        .stTabs [data-baseweb="tab-list"] {
            gap: 0.4rem;
            background-color: #E2E8F0;
            padding: 0.3rem;
            border-radius: 10px;
        }
        .stTabs [data-baseweb="tab"] {
            border-radius: 8px;
            padding: 0.45rem 0.95rem;
            font-weight: 600;
            color: #334155;
        }
        .stTabs [aria-selected="true"] {
            background-color: #FFFFFF !important;
            color: #1D4ED8 !important;
            box-shadow: 0 1px 4px rgba(15, 23, 42, 0.08);
        }

        /* Sidebar polish */
        [data-testid="stSidebar"] {
            background-color: #FFFFFF;
            border-right: 1px solid #E2E8F0;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_hero_header(mode: str, table_name: str) -> None:
    """Render a clean top header banner showing the active Big Data stack."""
    storage_badge = "Hadoop 3.2.4 HDFS" if mode == "hdfs" else "Standalone Local FS"
    st.markdown(
        f"""
        <div class="hero-banner">
            <div class="hero-badge">INT312 Big Data Fundamentals &bull; Apache HBase 2.5.10 &bull; {storage_badge} &bull; Table: {table_name}</div>
            <div class="hero-title">Real-Time Stock Market Tick Data Storage &amp; Query System</div>
            <p class="hero-subtitle">
                Low-latency NoSQL tick storage, reverse-timestamp range scans, Pandas/NumPy market analytics, and live Thrift monitoring.
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def init_session_metrics() -> None:
    """Initialize session-state containers for real query latency tracking."""
    if "query_metrics" not in st.session_state:
        st.session_state["query_metrics"] = []
    if "live_prices" not in st.session_state:
        st.session_state["live_prices"] = {}


def record_query_metric(query_name: str, latency_ms: float, rows_returned: int) -> None:
    """Log an actual HBase query execution into Streamlit session state."""
    init_session_metrics()
    st.session_state["query_metrics"].append(
        {
            "query": query_name,
            "latency_ms": round(float(latency_ms), 2),
            "rows": int(rows_returned),
        }
    )
    st.session_state["query_metrics"] = st.session_state["query_metrics"][-100:]


def load_benchmark_json(filename: str) -> Optional[dict]:
    """Load a saved benchmark JSON file from `results/benchmarks/` if present."""
    path: Path = BENCHMARKS_DIR / filename
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def render_connection_banner(status: dict) -> None:
    """Display a clear HBase & storage mode status banner in the sidebar."""
    mode_label = (
        "HBase 2.5.10 + Hadoop 3.2.4 HDFS"
        if status.get("mode") == "hdfs"
        else "HBase 2.5.10 Standalone (Local FS)"
    )
    st.sidebar.markdown("### Cluster Status")
    if status.get("connected"):
        st.sidebar.success(
            f"**HBase Online**\n\n"
            f"- **Thrift:** `{status['host']}:{status['port']}`\n"
            f"- **Mode:** {mode_label}\n"
            f"- **Tables:** {', '.join(status.get('tables', [])) or 'None yet'}"
        )
    else:
        st.sidebar.error(
            f"**HBase Offline**\n\n"
            f"- **Thrift:** `{status.get('host')}:{status.get('port')}`\n"
            f"- **Error:** `{status.get('error')}`\n\n"
            f"Run `powershell -ExecutionPolicy Bypass -File .\\scripts\\start_services.ps1`"
        )
