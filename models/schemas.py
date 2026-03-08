"""
Core data models for the Memecoin Trading Bot.
All domain objects are defined here as dataclasses for clarity and ease of use.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Optional


# ──────────────────────────── Enums ────────────────────────────


class Chain(str, Enum):
    SOLANA = "solana"
    ETHEREUM = "ethereum"


class Side(str, Enum):
    BUY = "BUY"
    SELL = "SELL"


class SignalType(str, Enum):
    BUY = "BUY"
    SELL = "SELL"
    HOLD = "HOLD"


class RiskLevel(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


# ──────────────────────────── Token ────────────────────────────


@dataclass
class TokenInfo:
    """Represents a token/coin detected by the scanner."""
    address: str
    name: str
    symbol: str
    chain: str = "solana"
    liquidity_usd: float = 0.0
    volume_24h: float = 0.0
    price_usd: float = 0.0
    price_change_5m: float = 0.0
    price_change_1h: float = 0.0
    market_cap: float = 0.0
    pair_address: str = ""
    dex: str = ""
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


# ──────────────────────────── Security ─────────────────────────


@dataclass
class SecurityReport:
    """Result of a security audit on a token's smart contract."""
    token_address: str
    token_name: str = ""
    is_honeypot: bool = False
    has_mint_authority: bool = False
    is_liquidity_locked: bool = False
    liquidity_lock_pct: float = 0.0
    top_holder_pct: float = 0.0        # % held by top 10 wallets
    buy_tax_pct: float = 0.0
    sell_tax_pct: float = 0.0
    is_open_source: bool = True
    owner_can_change_balance: bool = False
    
    # ── V2 Custom Risk Metrics ──
    age_hours: float = 0.0
    liquidity_to_mcap_ratio: float = 0.0
    is_custom_risk_passed: bool = True
    
    risk_score: int = 0                 # 0 (safe) → 100 (scam)
    flags: list[str] = field(default_factory=list)
    audited_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    @property
    def passed(self) -> bool:
        return self.risk_score < 40


# ──────────────────────────── Trading ──────────────────────────


@dataclass
class Signal:
    """A buy/sell/hold signal emitted by a strategy."""
    signal_type: SignalType
    token: TokenInfo
    strategy_name: str
    confidence: float = 0.0            # 0.0 – 1.0
    reason: str = ""
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass
class TradeOrder:
    """An order submitted to the simulation engine."""
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    side: Side = Side.BUY
    token_address: str = ""
    token_symbol: str = ""
    quantity_usd: float = 0.0          # notional value in USD
    price: float = 0.0
    strategy_name: str = ""
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass
class TradeFill:
    """The result of an executed (simulated) order."""
    order_id: str = ""
    side: Side = Side.BUY
    token_address: str = ""
    token_symbol: str = ""
    quantity_usd: float = 0.0          # notional before fees
    fill_price: float = 0.0            # price after slippage
    slippage_usd: float = 0.0
    fee_usd: float = 0.0
    net_cost_usd: float = 0.0          # total deducted / received
    strategy_name: str = ""
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


# ──────────────────────────── Portfolio ─────────────────────────


@dataclass
class Position:
    """An open position in the paper-trading portfolio."""
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    token_address: str = ""
    token_symbol: str = ""
    entry_price: float = 0.0
    current_price: float = 0.0
    quantity_tokens: float = 0.0       # number of tokens held
    cost_basis_usd: float = 0.0       # total USD spent (incl. fees)
    strategy_name: str = ""
    opened_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    highest_price: float = 0.0         # for trailing stop

    @property
    def market_value(self) -> float:
        return self.quantity_tokens * self.current_price

    @property
    def unrealized_pnl(self) -> float:
        return self.market_value - self.cost_basis_usd

    @property
    def unrealized_pnl_pct(self) -> float:
        if self.cost_basis_usd == 0:
            return 0.0
        return (self.unrealized_pnl / self.cost_basis_usd) * 100


@dataclass
class PortfolioStats:
    """Aggregate statistics for the portfolio."""
    total_trades: int = 0
    winning_trades: int = 0
    losing_trades: int = 0
    total_pnl: float = 0.0
    win_rate: float = 0.0
    best_trade_pnl: float = 0.0
    worst_trade_pnl: float = 0.0
    avg_trade_pnl: float = 0.0


@dataclass
class Portfolio:
    """Paper-trading portfolio state."""
    balance: float = 10_000.0
    initial_balance: float = 10_000.0
    positions: dict[str, Position] = field(default_factory=dict)  # keyed by position id
    trade_history: list[TradeFill] = field(default_factory=list)
    equity_curve: list[tuple[datetime, float]] = field(default_factory=list)
    security_log: list[SecurityReport] = field(default_factory=list)
    stats: PortfolioStats = field(default_factory=PortfolioStats)

    @property
    def total_equity(self) -> float:
        positions_value = sum(p.market_value for p in self.positions.values())
        return self.balance + positions_value

    def snapshot_equity(self) -> None:
        self.equity_curve.append((datetime.now(timezone.utc), self.total_equity))
