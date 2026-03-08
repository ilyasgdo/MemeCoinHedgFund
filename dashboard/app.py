"""
Real-Time Dashboard — Plotly Dash web application.

Displays portfolio overview, active positions, trade history,
strategy performance, and security audit log.
Auto-refreshes every 2 seconds.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import dash
from dash import dcc, html, dash_table, Input, Output
import plotly.graph_objects as go

if TYPE_CHECKING:
    from simulation.engine import SimulationEngine


# ───────────────────── Theme Constants ─────────────────────

COLORS = {
    "bg": "#0f0f23",
    "card": "#1a1a3e",
    "accent": "#00d4ff",
    "green": "#00ff88",
    "red": "#ff4466",
    "text": "#e0e0ff",
    "muted": "#8888aa",
    "border": "#2a2a5e",
}

FONT = "'Segoe UI', 'Inter', 'Roboto', sans-serif"


# ───────────────────── Helpers ─────────────────────

def _card(children, **kwargs):
    """Wrap content in a styled card div."""
    style = {
        "backgroundColor": COLORS["card"],
        "borderRadius": "12px",
        "padding": "20px",
        "margin": "10px",
        "border": f"1px solid {COLORS['border']}",
        "boxShadow": "0 4px 20px rgba(0, 0, 0, 0.3)",
        **kwargs.pop("style", {}),
    }
    return html.Div(children, style=style, **kwargs)


def _metric(label: str, value_id: str):
    """A single metric card."""
    return _card([
        html.P(label, style={"color": COLORS["muted"], "margin": "0", "fontSize": "13px"}),
        html.H3(id=value_id, style={"color": COLORS["text"], "margin": "5px 0 0 0"}),
    ], style={"flex": "1", "minWidth": "160px", "textAlign": "center"})


# ───────────────────── App Factory ─────────────────────

def create_app(engine: "SimulationEngine") -> dash.Dash:
    """Create and configure the Dash application."""

    app = dash.Dash(
        __name__,
        title="MemeCoin HedgFund — Dashboard",
        update_title=None,
    )

    # ─── Layout ───

    app.layout = html.Div(
        style={
            "backgroundColor": COLORS["bg"],
            "minHeight": "100vh",
            "fontFamily": FONT,
            "color": COLORS["text"],
            "padding": "20px",
        },
        children=[
            # Auto-refresh interval
            dcc.Interval(id="refresh", interval=2000, n_intervals=0),

            # ── Header ──
            html.Div(
                style={
                    "textAlign": "center",
                    "marginBottom": "20px",
                    "borderBottom": f"2px solid {COLORS['accent']}",
                    "paddingBottom": "15px",
                },
                children=[
                    html.H1(
                        "🚀 MemeCoin HedgFund",
                        style={
                            "background": f"linear-gradient(90deg, {COLORS['accent']}, {COLORS['green']})",
                            "WebkitBackgroundClip": "text",
                            "WebkitTextFillColor": "transparent",
                            "fontSize": "36px",
                            "marginBottom": "5px",
                        },
                    ),
                    html.P(
                        "Real-Time Paper Trading Dashboard",
                        style={"color": COLORS["muted"], "fontSize": "14px"},
                    ),
                ],
            ),

            # ── Metric Cards Row ──
            html.Div(
                style={"display": "flex", "flexWrap": "wrap", "justifyContent": "center"},
                children=[
                    _metric("💰 Balance", "balance-val"),
                    _metric("📊 Total Equity", "equity-val"),
                    _metric("📈 Total PnL", "pnl-val"),
                    _metric("🏆 Win Rate", "winrate-val"),
                    _metric("📋 Total Trades", "trades-val"),
                    _metric("📂 Open Positions", "open-pos-val"),
                ],
            ),

            # ── Equity Curve Chart ──
            _card([
                html.H3("Equity Curve", style={"color": COLORS["accent"], "marginTop": "0"}),
                dcc.Graph(id="equity-chart", config={"displayModeBar": False}),
            ], style={"marginTop": "15px"}),

            # ── Two-Column: Positions + Trade History ──
            html.Div(
                style={"display": "flex", "flexWrap": "wrap"},
                children=[
                    # Active Positions
                    _card([
                        html.H3(
                            "Active Positions",
                            style={"color": COLORS["green"], "marginTop": "0"},
                        ),
                        dash_table.DataTable(
                            id="positions-table",
                            columns=[
                                {"name": "Symbol", "id": "symbol"},
                                {"name": "Entry $", "id": "entry_price"},
                                {"name": "Current $", "id": "current_price"},
                                {"name": "Qty", "id": "quantity"},
                                {"name": "Value $", "id": "market_value"},
                                {"name": "PnL $", "id": "pnl"},
                                {"name": "PnL %", "id": "pnl_pct"},
                                {"name": "Strategy", "id": "strategy"},
                            ],
                            data=[],
                            style_header={
                                "backgroundColor": COLORS["bg"],
                                "color": COLORS["accent"],
                                "fontWeight": "bold",
                                "border": "none",
                            },
                            style_cell={
                                "backgroundColor": COLORS["card"],
                                "color": COLORS["text"],
                                "border": f"1px solid {COLORS['border']}",
                                "textAlign": "center",
                                "fontSize": "13px",
                                "padding": "8px",
                            },
                            style_data_conditional=[
                                {
                                    "if": {
                                        "filter_query": "{pnl} > 0",
                                        "column_id": "pnl",
                                    },
                                    "color": COLORS["green"],
                                },
                                {
                                    "if": {
                                        "filter_query": "{pnl} < 0",
                                        "column_id": "pnl",
                                    },
                                    "color": COLORS["red"],
                                },
                            ],
                        ),
                    ], style={"flex": "1", "minWidth": "400px"}),

                    # Trade History
                    _card([
                        html.H3(
                            "Trade History",
                            style={"color": COLORS["accent"], "marginTop": "0"},
                        ),
                        dash_table.DataTable(
                            id="history-table",
                            columns=[
                                {"name": "Side", "id": "side"},
                                {"name": "Symbol", "id": "symbol"},
                                {"name": "Amount $", "id": "amount_usd"},
                                {"name": "Price", "id": "fill_price"},
                                {"name": "Net $", "id": "net"},
                                {"name": "Strategy", "id": "strategy"},
                                {"name": "Time", "id": "timestamp"},
                            ],
                            data=[],
                            page_size=15,
                            style_header={
                                "backgroundColor": COLORS["bg"],
                                "color": COLORS["accent"],
                                "fontWeight": "bold",
                                "border": "none",
                            },
                            style_cell={
                                "backgroundColor": COLORS["card"],
                                "color": COLORS["text"],
                                "border": f"1px solid {COLORS['border']}",
                                "textAlign": "center",
                                "fontSize": "13px",
                                "padding": "8px",
                            },
                            style_data_conditional=[
                                {
                                    "if": {
                                        "filter_query": '{side} = "BUY"',
                                        "column_id": "side",
                                    },
                                    "color": COLORS["green"],
                                },
                                {
                                    "if": {
                                        "filter_query": '{side} = "SELL"',
                                        "column_id": "side",
                                    },
                                    "color": COLORS["red"],
                                },
                            ],
                        ),
                    ], style={"flex": "1", "minWidth": "400px"}),
                ],
            ),

            # ── Security Audit Log ──
            _card([
                html.H3(
                    "🛡️ Security Audit Log",
                    style={"color": COLORS["accent"], "marginTop": "0"},
                ),
                dash_table.DataTable(
                    id="security-table",
                    columns=[
                        {"name": "Token", "id": "token"},
                        {"name": "Honeypot", "id": "honeypot"},
                        {"name": "Mintable", "id": "mintable"},
                        {"name": "Liq Locked", "id": "liq_locked"},
                        {"name": "Buy Tax %", "id": "buy_tax"},
                        {"name": "Sell Tax %", "id": "sell_tax"},
                        {"name": "Top Hold %", "id": "top_holders"},
                        {"name": "Risk", "id": "risk_score"},
                        {"name": "Passed", "id": "passed"},
                        {"name": "Flags", "id": "flags"},
                    ],
                    data=[],
                    page_size=10,
                    style_header={
                        "backgroundColor": COLORS["bg"],
                        "color": COLORS["accent"],
                        "fontWeight": "bold",
                        "border": "none",
                    },
                    style_cell={
                        "backgroundColor": COLORS["card"],
                        "color": COLORS["text"],
                        "border": f"1px solid {COLORS['border']}",
                        "textAlign": "center",
                        "fontSize": "12px",
                        "padding": "6px",
                        "maxWidth": "200px",
                        "overflow": "hidden",
                        "textOverflow": "ellipsis",
                    },
                    style_data_conditional=[
                        {
                            "if": {
                                "filter_query": "{passed} = true",
                                "column_id": "passed",
                            },
                            "color": COLORS["green"],
                        },
                        {
                            "if": {
                                "filter_query": "{passed} = false",
                                "column_id": "passed",
                            },
                            "color": COLORS["red"],
                        },
                    ],
                ),
            ], style={"marginTop": "15px"}),

            # ── Footer ──
            html.Div(
                style={
                    "textAlign": "center",
                    "marginTop": "30px",
                    "color": COLORS["muted"],
                    "fontSize": "12px",
                },
                children=[
                    html.P("⚠️ PAPER TRADING ONLY — No real funds at risk"),
                    html.P("Auto-refreshes every 2 seconds"),
                ],
            ),
        ],
    )

    # ─── Callbacks ───

    @app.callback(
        [
            Output("balance-val", "children"),
            Output("equity-val", "children"),
            Output("pnl-val", "children"),
            Output("winrate-val", "children"),
            Output("trades-val", "children"),
            Output("open-pos-val", "children"),
            Output("equity-chart", "figure"),
            Output("positions-table", "data"),
            Output("history-table", "data"),
            Output("security-table", "data"),
        ],
        [Input("refresh", "n_intervals")],
    )
    def update_dashboard(_n):
        stats = engine.get_stats()
        positions = engine.get_positions_summary()
        history = engine.get_trade_history()
        security = engine.get_security_log()
        equity = engine.get_equity_curve()

        # PnL color
        pnl = stats["total_pnl"]
        pnl_color = COLORS["green"] if pnl >= 0 else COLORS["red"]
        pnl_text = f"${pnl:+,.2f} ({stats['total_pnl_pct']:+.1f}%)"

        # Equity chart
        fig = go.Figure()
        if equity:
            fig.add_trace(go.Scatter(
                x=[e["timestamp"] for e in equity],
                y=[e["equity"] for e in equity],
                mode="lines",
                line=dict(color=COLORS["accent"], width=2),
                fill="tozeroy",
                fillcolor="rgba(0, 212, 255, 0.1)",
            ))
        fig.update_layout(
            paper_bgcolor=COLORS["card"],
            plot_bgcolor=COLORS["card"],
            font=dict(color=COLORS["text"]),
            margin=dict(l=40, r=20, t=10, b=30),
            height=280,
            xaxis=dict(gridcolor=COLORS["border"]),
            yaxis=dict(gridcolor=COLORS["border"], tickprefix="$"),
        )

        return (
            f"${stats['balance']:,.2f}",
            f"${stats['total_equity']:,.2f}",
            html.Span(pnl_text, style={"color": pnl_color}),
            f"{stats['win_rate']:.0f}%",
            str(stats["total_trades"]),
            str(stats["open_positions"]),
            fig,
            positions,
            history,
            security,
        )

    return app
