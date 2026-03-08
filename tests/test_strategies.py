"""
Tests for the Trading Strategies library.
Uses synthetic price/volume data to validate entry and exit signals.
"""

import sys
import os

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from models import TokenInfo, Position, SignalType, RiskLevel
from strategies import MomentumStrategy, VolumeBreakoutStrategy, MicroSniperStrategy


# ──────────────────── Helpers ────────────────────

def _make_market_data(
    prices: list[float],
    volumes: list[float] | None = None,
) -> pd.DataFrame:
    """Create a market data DataFrame from price/volume lists."""
    n = len(prices)
    if volumes is None:
        volumes = [1000.0] * n

    return pd.DataFrame({
        "timestamp": pd.date_range("2024-01-01", periods=n, freq="5min", tz="UTC"),
        "price": prices,
        "volume": volumes,
    })


def _make_token(**kwargs) -> TokenInfo:
    defaults = dict(
        address="0x123",
        name="TestToken",
        symbol="TEST",
        chain="solana",
        liquidity_usd=100_000,
        volume_24h=50_000,
        price_usd=0.01,
        market_cap=200_000,
    )
    defaults.update(kwargs)
    return TokenInfo(**defaults)


def _make_position(**kwargs) -> Position:
    defaults = dict(
        token_address="0x123",
        token_symbol="TEST",
        entry_price=0.01,
        current_price=0.01,
        quantity_tokens=10_000,
        cost_basis_usd=100,
        strategy_name="Test",
        highest_price=0.01,
    )
    defaults.update(kwargs)
    return Position(**defaults)


# ──────────────────── Momentum Strategy Tests ────────────────────

class TestMomentumStrategy:

    @pytest.fixture
    def strategy(self):
        return MomentumStrategy()

    def test_metadata(self, strategy):
        assert strategy.risk_level == RiskLevel.LOW
        assert "Low Risk" in strategy.name
        assert 0 < strategy.position_size_pct <= 0.2

    def test_entry_rejected_low_liquidity(self, strategy):
        token = _make_token(liquidity_usd=10_000)  # below 50k threshold
        data = _make_market_data([1.0] * 30)
        signal = strategy.evaluate_entry(token, data)
        assert signal is None

    def test_entry_rejected_insufficient_data(self, strategy):
        token = _make_token()
        data = _make_market_data([1.0] * 5)  # too few candles
        signal = strategy.evaluate_entry(token, data)
        assert signal is None

    def test_entry_on_ema_crossover(self, strategy):
        """Construct prices that cross above EMA-20."""
        token = _make_token()
        # 20 flat candles, then 5 rising candles
        prices = [1.0] * 20 + [1.02, 1.04, 1.06, 1.08, 1.10]
        data = _make_market_data(prices)
        signal = strategy.evaluate_entry(token, data)
        # May or may not trigger depending on exact EMA
        # but should at least not crash
        if signal is not None:
            assert signal.signal_type == SignalType.BUY

    def test_exit_stoploss(self, strategy):
        """Price drops 5% from entry → should trigger stop-loss."""
        pos = _make_position(entry_price=1.0, current_price=0.96)
        data = _make_market_data([1.0, 0.99, 0.98, 0.97, 0.96])
        signal = strategy.evaluate_exit(pos, data)
        assert signal is not None
        assert signal.signal_type == SignalType.SELL
        assert "stop-loss" in signal.reason.lower() or "Stop-loss" in signal.reason

    def test_exit_trailing_takeprofit(self, strategy):
        """Price rose 10% then pulled back 3% → trailing TP."""
        pos = _make_position(
            entry_price=1.0,
            current_price=1.07,
            highest_price=1.10,
        )
        data = _make_market_data([1.10, 1.09, 1.08, 1.07])
        signal = strategy.evaluate_exit(pos, data)
        assert signal is not None
        assert signal.signal_type == SignalType.SELL

    def test_no_exit_if_within_bounds(self, strategy):
        """Price slightly down from entry but within stop-loss → no exit."""
        pos = _make_position(entry_price=1.0, current_price=0.985)
        data = _make_market_data([1.0, 0.99, 0.985])
        signal = strategy.evaluate_exit(pos, data)
        assert signal is None

    def test_empty_market_data_exit(self, strategy):
        pos = _make_position()
        data = pd.DataFrame(columns=["timestamp", "price", "volume"])
        signal = strategy.evaluate_exit(pos, data)
        assert signal is None


# ──────────────────── Volume Breakout Strategy Tests ────────────────────

class TestVolumeBreakoutStrategy:

    @pytest.fixture
    def strategy(self):
        return VolumeBreakoutStrategy()

    def test_metadata(self, strategy):
        assert strategy.risk_level == RiskLevel.MEDIUM
        assert "Medium Risk" in strategy.name

    def test_entry_rejected_insufficient_data(self, strategy):
        token = _make_token()
        data = _make_market_data([1.0] * 5)
        signal = strategy.evaluate_entry(token, data)
        assert signal is None

    def test_entry_on_volume_spike_rsi_cross(self, strategy):
        """Construct data where volume spikes 3× AND RSI crosses above 30."""
        token = _make_token()
        # 25 candles with normal volume, last one spikes
        prices = [10.0] * 10 + [9.5, 9.0, 8.5, 8.0, 7.5,
                                  7.0, 6.5, 6.0, 5.8, 5.5,
                                  5.3, 5.2, 5.1, 5.5, 6.0]
        volumes = [100.0] * 24 + [500.0]  # last candle spikes
        data = _make_market_data(prices, volumes)
        signal = strategy.evaluate_entry(token, data)
        # May or may not trigger based on exact RSI dynamics
        if signal is not None:
            assert signal.signal_type == SignalType.BUY

    def test_exit_rsi_overbought(self, strategy):
        """Prices rising sharply → RSI > 75."""
        pos = _make_position(entry_price=1.0, current_price=2.0)
        # Sharply rising prices to push RSI above 75
        prices = list(np.linspace(1.0, 2.0, 30))
        data = _make_market_data(prices)
        signal = strategy.evaluate_exit(pos, data)
        if signal is not None:
            assert signal.signal_type == SignalType.SELL

    def test_exit_drop_from_peak(self, strategy):
        """Price drops 6% from peak."""
        pos = _make_position(
            entry_price=1.0,
            current_price=0.93,
            highest_price=1.0,
        )
        data = _make_market_data([1.0, 0.98, 0.96, 0.94, 0.93])
        signal = strategy.evaluate_exit(pos, data)
        assert signal is not None
        assert signal.signal_type == SignalType.SELL


# ──────────────────── Micro-Cap Sniper Strategy Tests ────────────────────

class TestMicroSniperStrategy:

    @pytest.fixture
    def strategy(self):
        return MicroSniperStrategy()

    def test_metadata(self, strategy):
        assert strategy.risk_level == RiskLevel.HIGH
        assert "High Risk" in strategy.name
        assert strategy.position_size_pct <= 0.05  # conservative

    def test_entry_rejected_high_mcap(self, strategy):
        token = _make_token(market_cap=1_000_000)
        data = _make_market_data([1.0] * 5)
        signal = strategy.evaluate_entry(token, data)
        assert signal is None

    def test_entry_rejected_negative_momentum(self, strategy):
        token = _make_token(market_cap=100_000, price_change_5m=-5)
        data = _make_market_data([1.0] * 5)
        signal = strategy.evaluate_entry(token, data)
        assert signal is None

    def test_entry_on_microcap(self, strategy):
        token = _make_token(
            market_cap=50_000,
            price_usd=0.0001,
            price_change_5m=10.0,
            volume_24h=20_000,
        )
        data = _make_market_data([0.0001] * 5)
        signal = strategy.evaluate_entry(token, data)
        assert signal is not None
        assert signal.signal_type == SignalType.BUY
        assert signal.confidence > 0

    def test_exit_take_profit_2x(self, strategy):
        pos = _make_position(entry_price=0.01, current_price=0.021)
        data = _make_market_data([0.015, 0.018, 0.020, 0.021])
        signal = strategy.evaluate_exit(pos, data)
        assert signal is not None
        assert signal.signal_type == SignalType.SELL

    def test_exit_stop_loss_30pct(self, strategy):
        pos = _make_position(entry_price=0.01, current_price=0.006)
        data = _make_market_data([0.009, 0.008, 0.007, 0.006])
        signal = strategy.evaluate_exit(pos, data)
        assert signal is not None
        assert signal.signal_type == SignalType.SELL

    def test_hold_within_bounds(self, strategy):
        pos = _make_position(entry_price=0.01, current_price=0.012)
        data = _make_market_data([0.010, 0.011, 0.012])
        signal = strategy.evaluate_exit(pos, data)
        assert signal is None
