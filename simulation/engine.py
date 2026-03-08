"""
Simulation Engine — Paper-Trading Execution Layer.

Manages portfolio state, simulates order fills with realistic slippage
and gas fees, tracks PnL, and generates equity curves.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Optional

from loguru import logger

from config import settings
from models import (
    TokenInfo,
    Position,
    Portfolio,
    PortfolioStats,
    TradeOrder,
    TradeFill,
    Side,
    Signal,
    SignalType,
    SecurityReport,
)


class SimulationEngine:
    """
    Paper-trading simulation engine.

    All trades are simulated in-memory with configurable slippage and gas fees.
    No real funds are at risk.
    """

    def __init__(
        self,
        initial_balance: Optional[float] = None,
        slippage_pct: Optional[float] = None,
        gas_fee_usd: Optional[float] = None,
    ) -> None:
        balance = initial_balance or settings.INITIAL_BALANCE
        self.portfolio = Portfolio(
            balance=balance,
            initial_balance=balance,
        )
        self.slippage_pct = slippage_pct if slippage_pct is not None else settings.SLIPPAGE_PCT
        self.gas_fee_usd = gas_fee_usd if gas_fee_usd is not None else settings.GAS_FEE_USD

        # Snapshot initial equity
        self.portfolio.snapshot_equity()

        logger.info(
            f"[SimEngine] Initialized — balance=${balance:,.2f}, "
            f"slippage={self.slippage_pct}%, gas=${self.gas_fee_usd}"
        )

    # ──────────────────── Order Execution ────────────────────

    def execute_buy(
        self,
        token: TokenInfo,
        amount_usd: float,
        strategy_name: str = "",
    ) -> Optional[TradeFill]:
        """
        Simulate buying a token.

        Args:
            token:          Token to buy.
            amount_usd:     Notional USD to spend.
            strategy_name:  Name of the strategy that triggered this trade.

        Returns:
            TradeFill if successful, None if insufficient balance.
        """
        if token.price_usd <= 0:
            logger.warning(f"[SimEngine] Cannot buy {token.symbol} — price is 0")
            return None

        total_cost = amount_usd + self.gas_fee_usd
        if total_cost > self.portfolio.balance:
            logger.warning(
                f"[SimEngine] Insufficient balance for {token.symbol}: "
                f"need ${total_cost:.2f}, have ${self.portfolio.balance:.2f}"
            )
            return None

        # Apply slippage: buy at a worse (higher) price
        slippage_mult = 1 + (self.slippage_pct / 100)
        fill_price = token.price_usd * slippage_mult
        slippage_cost = amount_usd * (self.slippage_pct / 100)

        # Calculate token quantity received
        quantity_tokens = amount_usd / fill_price

        # Create fill
        fill = TradeFill(
            order_id=uuid.uuid4().hex[:12],
            side=Side.BUY,
            token_address=token.address,
            token_symbol=token.symbol,
            quantity_usd=amount_usd,
            fill_price=fill_price,
            slippage_usd=slippage_cost,
            fee_usd=self.gas_fee_usd,
            net_cost_usd=total_cost,
            strategy_name=strategy_name,
        )

        # Create position
        position = Position(
            token_address=token.address,
            token_symbol=token.symbol,
            entry_price=fill_price,
            current_price=fill_price,
            quantity_tokens=quantity_tokens,
            cost_basis_usd=total_cost,
            strategy_name=strategy_name,
            highest_price=fill_price,
        )

        # Update portfolio
        self.portfolio.balance -= total_cost
        self.portfolio.positions[position.id] = position
        self.portfolio.trade_history.append(fill)
        self.portfolio.snapshot_equity()

        logger.info(
            f"[SimEngine] BUY {token.symbol} — "
            f"${amount_usd:.2f} @ ${fill_price:.8f} "
            f"(qty={quantity_tokens:.4f}, slip=${slippage_cost:.4f}, "
            f"gas=${self.gas_fee_usd})"
        )

        return fill

    def execute_sell(
        self,
        position_id: str,
        current_price: float,
    ) -> Optional[TradeFill]:
        """
        Simulate selling (closing) an entire position.

        Args:
            position_id:    ID of the position to close.
            current_price:  Current market price of the token.

        Returns:
            TradeFill if successful, None if position not found.
        """
        position = self.portfolio.positions.get(position_id)
        if position is None:
            logger.warning(f"[SimEngine] Position {position_id} not found")
            return None

        # Apply slippage: sell at a worse (lower) price
        slippage_mult = 1 - (self.slippage_pct / 100)
        fill_price = current_price * slippage_mult
        gross_proceeds = position.quantity_tokens * fill_price
        slippage_cost = position.quantity_tokens * current_price * (self.slippage_pct / 100)
        net_proceeds = gross_proceeds - self.gas_fee_usd

        # Create fill
        fill = TradeFill(
            order_id=uuid.uuid4().hex[:12],
            side=Side.SELL,
            token_address=position.token_address,
            token_symbol=position.token_symbol,
            quantity_usd=gross_proceeds,
            fill_price=fill_price,
            slippage_usd=slippage_cost,
            fee_usd=self.gas_fee_usd,
            net_cost_usd=net_proceeds,
            strategy_name=position.strategy_name,
        )

        # Calculate realized PnL for this trade
        realized_pnl = net_proceeds - position.cost_basis_usd

        # Update portfolio
        self.portfolio.balance += net_proceeds
        del self.portfolio.positions[position_id]
        self.portfolio.trade_history.append(fill)

        # Update stats
        stats = self.portfolio.stats
        stats.total_trades += 1
        stats.total_pnl += realized_pnl

        if realized_pnl >= 0:
            stats.winning_trades += 1
        else:
            stats.losing_trades += 1

        stats.best_trade_pnl = max(stats.best_trade_pnl, realized_pnl)
        stats.worst_trade_pnl = min(stats.worst_trade_pnl, realized_pnl)

        if stats.total_trades > 0:
            stats.win_rate = (stats.winning_trades / stats.total_trades) * 100
            stats.avg_trade_pnl = stats.total_pnl / stats.total_trades

        self.portfolio.snapshot_equity()

        logger.info(
            f"[SimEngine] SELL {position.token_symbol} — "
            f"proceeds=${net_proceeds:.2f} @ ${fill_price:.8f}, "
            f"PnL=${realized_pnl:+.2f}"
        )

        return fill

    # ──────────────────── Price Updates ────────────────────

    def update_prices(self, price_map: dict[str, float]) -> None:
        """
        Update current prices for all open positions.

        Args:
            price_map: dict mapping token_address → current_price_usd
        """
        for pos in self.portfolio.positions.values():
            if pos.token_address in price_map:
                new_price = price_map[pos.token_address]
                pos.current_price = new_price
                if new_price > pos.highest_price:
                    pos.highest_price = new_price

    # ──────────────────── Signal Processing ────────────────────

    def process_signal(self, signal: Signal, balance_pct: float = 0.05) -> Optional[TradeFill]:
        """
        Process a strategy signal: buy or sell accordingly.

        Args:
            signal:      The strategy signal to process.
            balance_pct: Fraction of balance to allocate (for BUY signals).

        Returns:
            TradeFill if a trade was executed, None otherwise.
        """
        if signal.signal_type == SignalType.BUY:
            amount = self.portfolio.balance * balance_pct
            if amount < 1.0:
                return None
            return self.execute_buy(
                token=signal.token,
                amount_usd=amount,
                strategy_name=signal.strategy_name,
            )

        elif signal.signal_type == SignalType.SELL:
            # Find the position for this token + strategy
            for pid, pos in list(self.portfolio.positions.items()):
                if (
                    pos.token_address == signal.token.address
                    and pos.strategy_name == signal.strategy_name
                ):
                    return self.execute_sell(pid, pos.current_price)

        return None

    # ──────────────────── Security Log ────────────────────

    def log_security_report(self, report: SecurityReport) -> None:
        """Add a security audit report to the portfolio's security log."""
        self.portfolio.security_log.append(report)

    # ──────────────────── Statistics ────────────────────

    def get_stats(self) -> dict:
        """Return a summary dict of portfolio performance."""
        p = self.portfolio
        s = p.stats
        return {
            "balance": round(p.balance, 2),
            "total_equity": round(p.total_equity, 2),
            "initial_balance": p.initial_balance,
            "total_pnl": round(s.total_pnl, 2),
            "total_pnl_pct": round(
                ((p.total_equity - p.initial_balance) / p.initial_balance) * 100, 2
            ),
            "total_trades": s.total_trades,
            "winning_trades": s.winning_trades,
            "losing_trades": s.losing_trades,
            "win_rate": round(s.win_rate, 1),
            "best_trade": round(s.best_trade_pnl, 2),
            "worst_trade": round(s.worst_trade_pnl, 2),
            "avg_trade": round(s.avg_trade_pnl, 2),
            "open_positions": len(p.positions),
            "unrealized_pnl": round(
                sum(pos.unrealized_pnl for pos in p.positions.values()), 2
            ),
        }

    def get_positions_summary(self) -> list[dict]:
        """Return a list of dicts describing all open positions."""
        return [
            {
                "id": pos.id,
                "symbol": pos.token_symbol,
                "entry_price": round(pos.entry_price, 8),
                "current_price": round(pos.current_price, 8),
                "quantity": round(pos.quantity_tokens, 4),
                "cost_basis": round(pos.cost_basis_usd, 2),
                "market_value": round(pos.market_value, 2),
                "pnl": round(pos.unrealized_pnl, 2),
                "pnl_pct": round(pos.unrealized_pnl_pct, 1),
                "strategy": pos.strategy_name,
                "opened_at": pos.opened_at.isoformat(),
            }
            for pos in self.portfolio.positions.values()
        ]

    def get_trade_history(self) -> list[dict]:
        """Return a list of dicts describing all past trades."""
        return [
            {
                "order_id": f.order_id,
                "side": f.side.value,
                "symbol": f.token_symbol,
                "amount_usd": round(f.quantity_usd, 2),
                "fill_price": round(f.fill_price, 8),
                "slippage": round(f.slippage_usd, 4),
                "fee": round(f.fee_usd, 4),
                "net": round(f.net_cost_usd, 2),
                "strategy": f.strategy_name,
                "timestamp": f.timestamp.isoformat(),
            }
            for f in self.portfolio.trade_history
        ]

    def get_equity_curve(self) -> list[dict]:
        """Return the equity curve as a list of {timestamp, equity} dicts."""
        return [
            {"timestamp": ts.isoformat(), "equity": round(eq, 2)}
            for ts, eq in self.portfolio.equity_curve
        ]

    def get_security_log(self) -> list[dict]:
        """Return all security audit results."""
        return [
            {
                "token": r.token_name or r.token_address[:12],
                "address": r.token_address[:16] + "...",
                "honeypot": r.is_honeypot,
                "mintable": r.has_mint_authority,
                "liq_locked": r.is_liquidity_locked,
                "buy_tax": round(r.buy_tax_pct, 1),
                "sell_tax": round(r.sell_tax_pct, 1),
                "top_holders": round(r.top_holder_pct, 1),
                "risk_score": r.risk_score,
                "passed": r.passed,
                "flags": "; ".join(r.flags),
                "audited_at": r.audited_at.isoformat(),
            }
            for r in self.portfolio.security_log
        ]
