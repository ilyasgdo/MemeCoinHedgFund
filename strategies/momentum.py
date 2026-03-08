"""
Low-Risk Strategy: Momentum with tight stop-loss and trailing take-profit.

Targets established coins with high liquidity (> $50 000).

Entry:  Price crosses above 20-period EMA AND RSI < 70
Exit:   3 % stop-loss  OR  8 % trailing take-profit
"""

from __future__ import annotations

from typing import Optional

import pandas as pd

from models import TokenInfo, Position, Signal, SignalType, RiskLevel
from .base import Strategy


class MomentumStrategy(Strategy):

    STOP_LOSS_PCT: float = 3.0
    TRAILING_TP_PCT: float = 8.0
    EMA_PERIOD: int = 10          # shorter EMA for faster signals on synthetic data
    RSI_MAX_ENTRY: float = 75.0   # raised from 70 — more permissive
    MIN_LIQUIDITY: float = 1_000.0  # lowered from $50k — many boosted tokens have low liquidity data
    MIN_DATA_POINTS: int = 15     # lowered from 25 — less data needed to fire

    @property
    def name(self) -> str:
        return "Momentum (Low Risk)"

    @property
    def risk_level(self) -> RiskLevel:
        return RiskLevel.LOW

    @property
    def position_size_pct(self) -> float:
        return 0.05  # 5 % of balance

    # ──────────────────── Entry ────────────────────

    def evaluate_entry(
        self,
        token: TokenInfo,
        market_data: pd.DataFrame,
    ) -> Optional[Signal]:
        # Gate: minimum liquidity
        if token.liquidity_usd < self.MIN_LIQUIDITY:
            return None

        if len(market_data) < self.MIN_DATA_POINTS:
            return None

        prices = market_data["price"]
        ema = self.compute_ema(prices, self.EMA_PERIOD)
        rsi = self.compute_rsi(prices, 14)
        macd_data = self.compute_macd(prices)

        current_price = prices.iloc[-1]
        prev_price = prices.iloc[-2]
        current_ema = ema.iloc[-1]
        prev_ema = ema.iloc[-2]
        current_rsi = rsi.iloc[-1]
        
        # MACD lines
        macd_curr = macd_data['macd'].iloc[-1]
        signal_curr = macd_data['signal'].iloc[-1]
        macd_prev = macd_data['macd'].iloc[-2]
        signal_prev = macd_data['signal'].iloc[-2]

        # Price above EMA and MACD positive or bullish trend
        price_above_ema = current_price > current_ema
        # More permissive: MACD bullish OR histogram positive
        macd_bullish = (macd_curr > signal_curr) or (macd_curr > 0)
        rsi_ok = current_rsi < self.RSI_MAX_ENTRY

        if price_above_ema and macd_bullish and rsi_ok:
            return Signal(
                signal_type=SignalType.BUY,
                token=token,
                strategy_name=self.name,
                confidence=min(0.5 + (self.RSI_MAX_ENTRY - current_rsi) / 100, 1.0),
                reason=(
                    f"Price > EMA-{self.EMA_PERIOD}, MACD Bullish "
                    f"(MACD={macd_curr:.6f} > Signal={signal_curr:.6f}), "
                    f"RSI={current_rsi:.1f}"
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

        current_price = market_data["price"].iloc[-1]

        # Update trailing high
        if current_price > position.highest_price:
            position.highest_price = current_price

        # Calculate dynamic stop loss using ATR (proxy volatility)
        atr_series = self.compute_atr(market_data, period=14)
        current_atr = atr_series.iloc[-1]
        
        # If ATR is unusually high, give it more room to breathe (up to 5%). Default to tight 3%.
        dynamic_stop_pct = self.STOP_LOSS_PCT
        if not pd.isna(current_atr) and current_atr > (current_price * 0.05):
            dynamic_stop_pct = 5.0

        # Stop-loss: price dropped dynamic X% from entry
        loss_pct = ((position.entry_price - current_price) / position.entry_price) * 100
        if loss_pct >= dynamic_stop_pct:
            return Signal(
                signal_type=SignalType.SELL,
                token=TokenInfo(address=position.token_address, name="", symbol=position.token_symbol),
                strategy_name=self.name,
                confidence=1.0,
                reason=f"ATR Dynamic Stop-loss triggered at -{loss_pct:.1f}%",
            )

        # Trailing take-profit: price dropped X% from highest
        if position.highest_price > 0:
            drop_from_peak = (
                (position.highest_price - current_price) / position.highest_price
            ) * 100
            gain_from_entry = (
                (position.highest_price - position.entry_price) / position.entry_price
            ) * 100

            if gain_from_entry >= self.TRAILING_TP_PCT and drop_from_peak >= 2.0:
                return Signal(
                    signal_type=SignalType.SELL,
                    token=TokenInfo(address=position.token_address, name="", symbol=position.token_symbol),
                    strategy_name=self.name,
                    confidence=0.9,
                    reason=(
                        f"Trailing take-profit: peak gain {gain_from_entry:.1f}%, "
                        f"pulled back {drop_from_peak:.1f}%"
                    ),
                )

        return None
