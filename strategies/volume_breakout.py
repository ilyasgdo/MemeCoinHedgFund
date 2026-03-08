"""
Medium-Risk Strategy: Volume Breakout + RSI Filter.

Entry:  5-min volume exceeds 3× the rolling average AND RSI crosses above 30
Exit:   RSI > 75 (overbought) OR price drops 5% from peak
"""

from __future__ import annotations

from typing import Optional

import pandas as pd

from models import TokenInfo, Position, Signal, SignalType, RiskLevel
from .base import Strategy


class VolumeBreakoutStrategy(Strategy):

    VOLUME_SPIKE_RATIO: float = 1.5   # lowered from 3.0 — easier to trigger
    RSI_ENTRY_CROSS: float = 40.0      # raised from 30.0 — more permissive
    RSI_OVERBOUGHT: float = 75.0
    DROP_FROM_PEAK_PCT: float = 5.0
    VOLUME_WINDOW: int = 10            # shorter window to adapt to fewer candles
    MIN_DATA_POINTS: int = 15          # lowered from 25

    @property
    def name(self) -> str:
        return "Volume Breakout (Medium Risk)"

    @property
    def risk_level(self) -> RiskLevel:
        return RiskLevel.MEDIUM

    @property
    def position_size_pct(self) -> float:
        return 0.08  # 8 % of balance

    # ──────────────────── Entry ────────────────────

    def evaluate_entry(
        self,
        token: TokenInfo,
        market_data: pd.DataFrame,
    ) -> Optional[Signal]:
        if len(market_data) < self.MIN_DATA_POINTS:
            return None

        prices = market_data["price"]
        volumes = market_data["volume"]

        vol_ratio = self.compute_volume_ratio(volumes, self.VOLUME_WINDOW)
        rsi = self.compute_rsi(prices, 14)

        current_vol_ratio = vol_ratio.iloc[-1]
        current_rsi = rsi.iloc[-1]
        prev_rsi = rsi.iloc[-2]

        # Calculate VWAP
        vwap_series = self.compute_vwap(market_data)
        current_vwap = vwap_series.iloc[-1]
        current_price = prices.iloc[-1]

        # Volume must spike above threshold
        volume_spike = current_vol_ratio >= self.VOLUME_SPIKE_RATIO

        # RSI crosses above oversold threshold (bullish reversal)
        rsi_cross_up = prev_rsi <= self.RSI_ENTRY_CROSS and current_rsi > self.RSI_ENTRY_CROSS

        # V2: VWAP check — only a soft constraint (boost confidence, not hard gate)
        above_vwap = current_price > current_vwap

        if volume_spike and rsi_cross_up:
            return Signal(
                signal_type=SignalType.BUY,
                token=token,
                strategy_name=self.name,
                confidence=min(0.4 + current_vol_ratio / 10 + (0.1 if above_vwap else 0), 1.0),
                reason=(
                    f"Volume spike {current_vol_ratio:.1f}× average, "
                    f"RSI={current_rsi:.1f}{'(above VWAP)' if above_vwap else ''}"
                ),
            )

        return None

    # ──────────────────── Exit ────────────────────

    def evaluate_exit(
        self,
        position: Position,
        market_data: pd.DataFrame,
    ) -> Optional[Signal]:
        if market_data.empty:
            return None

        prices = market_data["price"]
        current_price = prices.iloc[-1]

        # Track peak
        if current_price > position.highest_price:
            position.highest_price = current_price

        # RSI overbought exit
        rsi = self.compute_rsi(prices, 14)
        current_rsi = rsi.iloc[-1]

        if current_rsi > self.RSI_OVERBOUGHT:
            return Signal(
                signal_type=SignalType.SELL,
                token=TokenInfo(address=position.token_address, name="", symbol=position.token_symbol),
                strategy_name=self.name,
                confidence=0.85,
                reason=f"RSI overbought at {current_rsi:.1f}",
            )

        # V2: Staged Take-Profit + Trailing Stop
        # If we are up 10% or more, tighten the drop allowance to protect profits
        gain_pct = ((current_price - position.entry_price) / position.entry_price) * 100
        allowed_drop = self.DROP_FROM_PEAK_PCT
        
        if gain_pct > 10.0:
            allowed_drop = 2.0  # Tighten stop to 2% from peak if we are deep in profit

        if position.highest_price > 0:
            drop_pct = (
                (position.highest_price - current_price) / position.highest_price
            ) * 100
            if drop_pct >= allowed_drop:
                reason = f"Price dropped {drop_pct:.1f}% from peak"
                if gain_pct > 10.0:
                    reason += f" (Staged Take-Profit secured {gain_pct:.1f}%)"
                    
                return Signal(
                    signal_type=SignalType.SELL,
                    token=TokenInfo(address=position.token_address, name="", symbol=position.token_symbol),
                    strategy_name=self.name,
                    confidence=0.9,
                    reason=f"Price dropped {drop_pct:.1f}% from peak",
                )

        return None
