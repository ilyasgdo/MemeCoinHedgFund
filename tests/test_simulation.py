"""
Tests for the Simulation Engine (Paper Trading).
Validates buy/sell execution, slippage, gas fees, PnL, and portfolio invariants.
"""

import sys
import os

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from models import TokenInfo, Signal, SignalType
from simulation.engine import SimulationEngine


# ──────────────────── Fixtures ────────────────────

@pytest.fixture
def engine():
    return SimulationEngine(
        initial_balance=10_000.0,
        slippage_pct=1.0,
        gas_fee_usd=0.01,
    )


@pytest.fixture
def token():
    return TokenInfo(
        address="0xTEST",
        name="TestCoin",
        symbol="TEST",
        price_usd=0.01,
    )


# ──────────────────── Buy Tests ────────────────────

class TestBuyExecution:

    def test_basic_buy(self, engine, token):
        fill = engine.execute_buy(token, 100.0, "TestStrategy")
        assert fill is not None
        assert fill.side.value == "BUY"
        assert fill.token_symbol == "TEST"
        assert fill.quantity_usd == 100.0
        assert fill.fee_usd == 0.01

    def test_buy_deducts_balance(self, engine, token):
        initial = engine.portfolio.balance
        fill = engine.execute_buy(token, 100.0, "TestStrategy")
        assert engine.portfolio.balance < initial
        # Balance should be reduced by amount + gas
        expected_deduction = 100.0 + 0.01
        assert abs((initial - engine.portfolio.balance) - expected_deduction) < 0.001

    def test_buy_creates_position(self, engine, token):
        fill = engine.execute_buy(token, 100.0, "TestStrategy")
        assert len(engine.portfolio.positions) == 1
        pos = list(engine.portfolio.positions.values())[0]
        assert pos.token_address == "0xTEST"
        assert pos.token_symbol == "TEST"

    def test_buy_applies_slippage(self, engine, token):
        fill = engine.execute_buy(token, 100.0, "TestStrategy")
        # Price should be higher due to slippage (worse for buyer)
        assert fill.fill_price > token.price_usd
        expected_price = token.price_usd * 1.01  # 1% slippage
        assert abs(fill.fill_price - expected_price) < 0.0001

    def test_buy_insufficient_balance(self, engine, token):
        fill = engine.execute_buy(token, 20_000.0, "TestStrategy")
        assert fill is None

    def test_buy_zero_price(self, engine):
        token = TokenInfo(address="0x", name="Bad", symbol="BAD", price_usd=0)
        fill = engine.execute_buy(token, 100.0, "TestStrategy")
        assert fill is None

    def test_multiple_buys(self, engine, token):
        engine.execute_buy(token, 100.0, "S1")
        engine.execute_buy(token, 200.0, "S2")
        assert len(engine.portfolio.positions) == 2
        assert engine.portfolio.balance < 10_000 - 300

    def test_buy_recorded_in_history(self, engine, token):
        fill = engine.execute_buy(token, 100.0, "TestStrategy")
        assert len(engine.portfolio.trade_history) == 1
        assert engine.portfolio.trade_history[0].order_id == fill.order_id


# ──────────────────── Sell Tests ────────────────────

class TestSellExecution:

    def test_basic_sell(self, engine, token):
        fill = engine.execute_buy(token, 100.0, "TestStrategy")
        pos_id = list(engine.portfolio.positions.keys())[0]

        sell_fill = engine.execute_sell(pos_id, token.price_usd * 1.5)
        assert sell_fill is not None
        assert sell_fill.side.value == "SELL"

    def test_sell_removes_position(self, engine, token):
        engine.execute_buy(token, 100.0, "TestStrategy")
        pos_id = list(engine.portfolio.positions.keys())[0]
        engine.execute_sell(pos_id, token.price_usd)
        assert len(engine.portfolio.positions) == 0

    def test_sell_credits_balance(self, engine, token):
        engine.execute_buy(token, 100.0, "TestStrategy")
        balance_after_buy = engine.portfolio.balance
        pos_id = list(engine.portfolio.positions.keys())[0]

        engine.execute_sell(pos_id, token.price_usd * 2)
        assert engine.portfolio.balance > balance_after_buy

    def test_sell_applies_slippage(self, engine, token):
        engine.execute_buy(token, 100.0, "TestStrategy")
        pos_id = list(engine.portfolio.positions.keys())[0]

        sell_price = 0.02
        sell_fill = engine.execute_sell(pos_id, sell_price)
        # Sell fill price should be lower (slippage hurts seller)
        assert sell_fill.fill_price < sell_price

    def test_sell_nonexistent_position(self, engine):
        fill = engine.execute_sell("nonexistent_id", 1.0)
        assert fill is None

    def test_sell_updates_stats(self, engine, token):
        engine.execute_buy(token, 100.0, "TestStrategy")
        pos_id = list(engine.portfolio.positions.keys())[0]
        engine.execute_sell(pos_id, token.price_usd * 2)

        stats = engine.portfolio.stats
        assert stats.total_trades == 1
        assert stats.winning_trades + stats.losing_trades == 1


# ──────────────────── Price Updates ────────────────────

class TestPriceUpdates:

    def test_update_position_price(self, engine, token):
        engine.execute_buy(token, 100.0, "TestStrategy")
        engine.update_prices({"0xTEST": 0.02})

        pos = list(engine.portfolio.positions.values())[0]
        assert pos.current_price == 0.02

    def test_update_tracks_highest(self, engine, token):
        engine.execute_buy(token, 100.0, "TestStrategy")
        engine.update_prices({"0xTEST": 0.05})
        engine.update_prices({"0xTEST": 0.03})

        pos = list(engine.portfolio.positions.values())[0]
        assert pos.highest_price == 0.05
        assert pos.current_price == 0.03

    def test_update_unknown_token_ignored(self, engine, token):
        engine.execute_buy(token, 100.0, "TestStrategy")
        engine.update_prices({"0xOTHER": 999.0})
        pos = list(engine.portfolio.positions.values())[0]
        assert pos.current_price != 999.0


# ──────────────────── PnL & Stats ────────────────────

class TestPnLAndStats:

    def test_unrealized_pnl_positive(self, engine, token):
        engine.execute_buy(token, 100.0, "TestStrategy")
        engine.update_prices({"0xTEST": 0.02})  # price doubled

        pos = list(engine.portfolio.positions.values())[0]
        assert pos.unrealized_pnl > 0

    def test_unrealized_pnl_negative(self, engine, token):
        engine.execute_buy(token, 100.0, "TestStrategy")
        engine.update_prices({"0xTEST": 0.005})  # price halved

        pos = list(engine.portfolio.positions.values())[0]
        assert pos.unrealized_pnl < 0

    def test_total_equity_includes_positions(self, engine, token):
        engine.execute_buy(token, 1000.0, "TestStrategy")
        equity = engine.portfolio.total_equity
        # Equity should be roughly equal to initial (minus slippage/gas)
        assert abs(equity - 10_000) < 50  # small deviation for fees

    def test_win_rate_calculation(self, engine, token):
        # Trade 1: win
        engine.execute_buy(token, 100.0, "S")
        pid1 = list(engine.portfolio.positions.keys())[0]
        engine.execute_sell(pid1, token.price_usd * 2)  # profit

        # Trade 2: loss
        engine.execute_buy(token, 100.0, "S")
        pid2 = list(engine.portfolio.positions.keys())[0]
        engine.execute_sell(pid2, token.price_usd * 0.5)  # loss

        stats = engine.portfolio.stats
        assert stats.total_trades == 2
        assert stats.winning_trades == 1
        assert stats.losing_trades == 1
        assert stats.win_rate == 50.0

    def test_equity_curve_grows(self, engine, token):
        initial_len = len(engine.portfolio.equity_curve)
        engine.execute_buy(token, 100.0, "S")
        assert len(engine.portfolio.equity_curve) > initial_len

    def test_get_stats_dict(self, engine, token):
        engine.execute_buy(token, 100.0, "TestStrategy")
        stats = engine.get_stats()
        assert "balance" in stats
        assert "total_equity" in stats
        assert "total_pnl" in stats
        assert "win_rate" in stats
        assert "open_positions" in stats


# ──────────────────── Signal Processing ────────────────────

class TestSignalProcessing:

    def test_process_buy_signal(self, engine, token):
        signal = Signal(
            signal_type=SignalType.BUY,
            token=token,
            strategy_name="TestStrategy",
        )
        fill = engine.process_signal(signal, balance_pct=0.1)
        assert fill is not None
        assert fill.side.value == "BUY"

    def test_process_hold_signal(self, engine, token):
        signal = Signal(
            signal_type=SignalType.HOLD,
            token=token,
            strategy_name="TestStrategy",
        )
        fill = engine.process_signal(signal)
        assert fill is None


# ──────────────────── Portfolio Invariants ────────────────────

class TestPortfolioInvariants:

    def test_balance_never_negative(self, engine, token):
        for _ in range(200):
            engine.execute_buy(token, 50.0, "S")
        assert engine.portfolio.balance >= 0

    def test_initial_equity_snapshot(self, engine):
        assert len(engine.portfolio.equity_curve) == 1
        assert engine.portfolio.equity_curve[0][1] == 10_000.0

    def test_get_positions_summary(self, engine, token):
        engine.execute_buy(token, 100.0, "TestStrategy")
        summary = engine.get_positions_summary()
        assert len(summary) == 1
        assert summary[0]["symbol"] == "TEST"

    def test_get_trade_history(self, engine, token):
        engine.execute_buy(token, 100.0, "TestStrategy")
        history = engine.get_trade_history()
        assert len(history) == 1
        assert history[0]["side"] == "BUY"
