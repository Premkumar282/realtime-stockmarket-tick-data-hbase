"""
Interactive Plotly charts for the Streamlit stock tick dashboard.

Every chart accepts DataFrames retrieved from HBase and handles empty data safely.
"""

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from plotly.subplots import make_subplots

PALETTE = ["#2563EB", "#10B981", "#F59E0B", "#EF4444", "#8B5CF6", "#0EA5E9"]


def _apply_clean_layout(fig: go.Figure, height: int = 420) -> go.Figure:
    """Apply consistent financial dashboard styling to Plotly figures."""
    fig.update_layout(
        height=height,
        template="plotly_white",
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="#FFFFFF",
        font=dict(family="Inter, Segoe UI, sans-serif", size=12, color="#0F172A"),
        margin=dict(l=24, r=24, t=48, b=24),
    )
    fig.update_xaxes(showgrid=True, gridcolor="#F1F5F9")
    fig.update_yaxes(showgrid=True, gridcolor="#F1F5F9")
    return fig


def create_overview_volume_vwap_chart(summary_df: pd.DataFrame) -> go.Figure:
    """Create a clean overview chart comparing VWAP vs Latest Price across symbols."""
    if summary_df is None or summary_df.empty:
        fig = go.Figure()
        fig.update_layout(title="No symbol summary data available")
        return _apply_clean_layout(fig, height=340)

    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            x=summary_df["symbol"],
            y=summary_df["latest_price"],
            name="Latest Price ($)",
            marker_color="#2563EB",
            text=summary_df["latest_price"].apply(lambda v: f"${v:,.2f}"),
            textposition="outside",
        )
    )
    if "vwap" in summary_df.columns:
        fig.add_trace(
            go.Bar(
                x=summary_df["symbol"],
                y=summary_df["vwap"],
                name="Window VWAP ($)",
                marker_color="#10B981",
                text=summary_df["vwap"].apply(lambda v: f"${v:,.2f}"),
                textposition="outside",
            )
        )

    fig.update_layout(
        title="Latest Price vs. Window VWAP by Stock",
        barmode="group",
        yaxis_title="Price ($)",
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
    )
    return _apply_clean_layout(fig, height=350)


def create_price_volume_chart(df: pd.DataFrame, symbol: str) -> go.Figure:
    """
    Create a two-panel Plotly chart showing tick price movement (with rolling mean)
    on top and trade volume bars below.
    """
    if df is None or df.empty:
        fig = go.Figure()
        fig.update_layout(title=f"{symbol} - No tick data available")
        return _apply_clean_layout(fig, height=420)

    ordered = df.sort_values("timestamp_ms", ascending=True).copy()
    ordered["dt"] = pd.to_datetime(ordered["timestamp_ms"], unit="ms", utc=True)

    fig = make_subplots(
        rows=2,
        cols=1,
        shared_xaxes=True,
        vertical_spacing=0.08,
        row_heights=[0.7, 0.3],
        subplot_titles=(f"{symbol} Tick Price Trajectory", "Traded Volume"),
    )

    fig.add_trace(
        go.Scatter(
            x=ordered["dt"],
            y=ordered["price"],
            mode="lines",
            name="Tick Price",
            line=dict(color="#2563EB", width=2.2),
            fill="tozeroy",
            fillcolor="rgba(37, 99, 235, 0.08)",
            hovertemplate="<b>$%{y:,.2f}</b><br>%{x}<extra></extra>",
        ),
        row=1,
        col=1,
    )

    if len(ordered) >= 5:
        rolling = ordered["price"].rolling(window=min(15, len(ordered)), min_periods=1).mean()
        fig.add_trace(
            go.Scatter(
                x=ordered["dt"],
                y=rolling,
                mode="lines",
                name="Moving Avg (15 ticks)",
                line=dict(color="#F59E0B", width=1.8, dash="dot"),
            ),
            row=1,
            col=1,
        )

    fig.add_trace(
        go.Bar(
            x=ordered["dt"],
            y=ordered["volume"],
            name="Volume",
            marker_color="#10B981",
            opacity=0.8,
        ),
        row=2,
        col=1,
    )

    fig.update_layout(
        hovermode="x unified",
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
    )
    _apply_clean_layout(fig, height=530)
    fig.update_yaxes(title_text="Price ($)", row=1, col=1)
    fig.update_yaxes(title_text="Volume", row=2, col=1)
    return fig


def create_multi_stock_comparison_chart(df: pd.DataFrame) -> go.Figure:
    """
    Compare multiple stocks on a normalized percentage-return scale from their
    earliest tick in the selected query window.
    """
    if df is None or df.empty:
        fig = go.Figure()
        fig.update_layout(title="No data for comparison")
        return _apply_clean_layout(fig, height=380)

    ordered = df.sort_values("timestamp_ms", ascending=True).copy()
    ordered["dt"] = pd.to_datetime(ordered["timestamp_ms"], unit="ms", utc=True)

    first_prices = ordered.groupby("symbol")["price"].transform("first")
    ordered["pct_from_start"] = ((ordered["price"] - first_prices) / first_prices) * 100.0

    fig = px.line(
        ordered,
        x="dt",
        y="pct_from_start",
        color="symbol",
        color_discrete_sequence=PALETTE,
        title="Multi-Stock Relative Price Movement (% Change from Window Start)",
        labels={"dt": "UTC Time", "pct_from_start": "Change (%)", "symbol": "Symbol"},
    )
    fig.update_layout(hovermode="x unified")
    return _apply_clean_layout(fig, height=400)


def create_benchmark_throughput_chart(scale_df: pd.DataFrame) -> go.Figure:
    """Plot ingestion throughput (records/sec) across benchmark dataset sizes."""
    completed = scale_df[scale_df["status"] == "completed"].copy()
    if completed.empty:
        fig = go.Figure()
        fig.update_layout(title="No completed ingestion benchmarks yet")
        return _apply_clean_layout(fig, height=360)

    completed["label"] = completed["target_records"].apply(lambda x: f"{int(x):,}")
    fig = px.bar(
        completed,
        x="label",
        y="throughput_rps",
        text="throughput_rps",
        title="Measured HBase Ingestion Throughput by Dataset Size",
        labels={"label": "Records Ingested", "throughput_rps": "Throughput (records/sec)"},
        color="throughput_rps",
        color_continuous_scale="Blues",
    )
    fig.update_traces(texttemplate="%{text:,.0f} rec/s", textposition="outside")
    fig.update_layout(showlegend=False, coloraxis_showscale=False)
    return _apply_clean_layout(fig, height=380)


def create_query_latency_chart(query_df: pd.DataFrame) -> go.Figure:
    """Plot average vs p95 query latency (ms) across query types."""
    if query_df is None or query_df.empty:
        fig = go.Figure()
        fig.update_layout(title="No query benchmarks yet")
        return _apply_clean_layout(fig, height=360)

    melted = query_df.melt(
        id_vars=["query_type"],
        value_vars=["avg_latency_ms", "p95_latency_ms"],
        var_name="Metric",
        value_name="Latency (ms)",
    )
    melted["Metric"] = melted["Metric"].map(
        {"avg_latency_ms": "Average Latency (ms)", "p95_latency_ms": "p95 Latency (ms)"}
    )

    fig = px.bar(
        melted,
        x="query_type",
        y="Latency (ms)",
        color="Metric",
        barmode="group",
        color_discrete_sequence=["#2563EB", "#F59E0B"],
        title="Measured HBase Query Latency by Query Pattern",
        labels={"query_type": "Query Pattern"},
    )
    return _apply_clean_layout(fig, height=380)
