"""
High-Risk Strategy: Micro-Cap Sniping.

Buys immediately on new pair detection if security audit passes.
Targets early-stage tokens with very low market cap.

Entry:  New pair detected + security passed + market cap < $500k
Exit:   2× from entry (take profit)  OR  −30 % (stop loss)
"""

from __future__ import annotations

from typing import Optional

import pandas as pd

from models import TokenInfo, Position, Signal, SignalType, RiskLevel
from .base import Strategy


class MicroSniperStrategy(Strategy):

    MAX_MARKET_CAP: float = 500_000.0
    TAKE_PROFIT_MULT: float = 2.0       # sell at 2× entry
    STOP_LOSS_PCT: float = 30.0          # cut at −30 %
    SLIPPAGE_TOLERANCE: float = 10.0     # accept up to 10 % slippage

    @property
    def name(self) -> str:
        return "Micro-Cap Sniper (High Risk)"

    @property
    def risk_level(self) -> RiskLevel:
        return RiskLevel.HIGH

    @property
    def position_size_pct(self) -> float:
        return 0.03  # 3 % of balance — small bets

    # ──────────────────── Entry ────────────────────

    def evaluate_entry(
        self,
        token: TokenInfo,
        market_data: pd.DataFrame,
    ) -> Optional[Signal]:
        """
        Sniper entry: buy immediately if the token is micro-cap and shows
        early momentum (positive 5-min price change).
        No complex indicators — speed is the priority.
        """
        # Gate: must be micro-cap
        if token.market_cap > self.MAX_MARKET_CAP and token.market_cap > 0:
            return None

        # Must have a price
        if token.price_usd <= 0:
            return None

        # Positive short-term momentum preferred
        if token.price_change_5m < 0:
            return None

        # V2: Acceleration Check (is the pump accelerating or slowing down?)
        # We need a few data points representing the last few minutes/cycles
        if len(market_data) > 3:
            accel = self.compute_acceleration(market_data["price"], period=1).iloc[-1]
            if not pd.isna(accel) and accel < 0:
                # Price is rising but slowing down; abort sniper entry
                return None

        confidence = 0.3
        reasons = [f"Micro-cap ({token.market_cap:.0f} USD)"]

        # Boost confidence for strong early momentum
        if token.price_change_5m > 5:
            confidence += 0.2
            reasons.append(f"+{token.price_change_5m:.1f}% in 5 min")

        if token.volume_24h > 10_000:
            confidence += 0.1
            reasons.append(f"Volume ${token.volume_24h:,.0f}")

        return Signal(
            signal_type=SignalType.BUY,
            token=token,
            strategy_name=self.name,
            confidence=min(confidence, 1.0),
            reason=" | ".join(reasons),
        )

    # ──────────────────── Exit ────────────────────

    def evaluate_exit(
        self,
        position: Position,
        market_data: pd.DataFrame,
    ) -> Optional[Signal]:
        if market_data.empty:
            return None

        current_price = market_data["price"].iloc[-1]

        # Take profit at 2×
        if position.entry_price > 0:
            gain_mult = current_price / position.entry_price
            if gain_mult >= self.TAKE_PROFIT_MULT:
                return Signal(
                    signal_type=SignalType.SELL,
                    token=TokenInfo(address=position.token_address, name="", symbol=position.token_symbol),
                    strategy_name=self.name,
                    confidence=1.0,
                    reason=f"Take profit at {gain_mult:.1f}× entry",
                )

            # Stop loss at −30 %
            loss_pct = (
                (position.entry_price - current_price) / position.entry_price
            ) * 100
            if loss_pct >= self.STOP_LOSS_PCT:
                return Signal(
                    signal_type=SignalType.SELL,
                    token=TokenInfo(address=position.token_address, name="", symbol=position.token_symbol),
                    strategy_name=self.name,
                    confidence=1.0,
                    reason=f"Stop-loss at −{loss_pct:.1f}%",
                )

            # V2: Time-in-trade limit
            # Micro-caps should pump fast. If we hold for 15+ mins and haven't hit target, cut it.
            held_duration = market_data["timestamp"].iloc[-1] - position.opened_at
            if held_duration.total_seconds() > 900:  # 15 minutes
                return Signal(
                    signal_type=SignalType.SELL,
                    token=TokenInfo(address=position.token_address, name="", symbol=position.token_symbol),
                    strategy_name=self.name,
                    confidence=0.9,
                    reason=f"Time-in-trade limit exceeded ({held_duration.total_seconds() / 60:.1f} mins)",
                )

        return None
