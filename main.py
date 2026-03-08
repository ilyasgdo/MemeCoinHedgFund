"""
MemeCoin HedgFund — Main Orchestrator

Wires all modules together:
  Scanner → Security Check → Strategy Evaluation → Simulation Execution

Launches the Dashboard in a background thread.
"""

from __future__ import annotations

import asyncio
import copy
import random
import signal
import sys
import threading
from datetime import datetime, timezone

import pandas as pd
from loguru import logger

from config import settings
from models import TokenInfo, SignalType
from scanner import DexScreenerScanner
from security import SecurityChecker
from simulation import SimulationEngine
from strategies import (
    MomentumStrategy,
    VolumeBreakoutStrategy,
    MicroSniperStrategy,
)
from dashboard import create_app


# ──────────────────── Logging Setup ────────────────────

logger.remove()
logger.add(
    sys.stderr,
    level=settings.LOG_LEVEL,
    format=(
        "<green>{time:HH:mm:ss}</green> | "
        "<level>{level: <7}</level> | "
        "<cyan>{message}</cyan>"
    ),
)


# ──────────────────── Synthetic Market Data ────────────────────

def _generate_synthetic_market_data(
    token: TokenInfo, num_candles: int = 30
) -> pd.DataFrame:
    """
    Generate synthetic price/volume candle data for a token.
    Used for strategy evaluation when we don't have historical data.
    """
    base_price = token.price_usd if token.price_usd > 0 else 0.00001
    base_volume = token.volume_24h / 24 if token.volume_24h > 0 else 1000

    prices, volumes, timestamps = [], [], []
    price = base_price

    for i in range(num_candles):
        # Random walk with slight drift
        change_pct = random.gauss(0.5, 3)  # slight positive drift
        price = price * (1 + change_pct / 100)
        price = max(price, base_price * 0.01)  # floor

        volume = base_volume * random.uniform(0.5, 3.0)

        prices.append(price)
        volumes.append(volume)
        timestamps.append(datetime.now(timezone.utc))

    return pd.DataFrame({
        "timestamp": timestamps,
        "price": prices,
        "volume": volumes,
    })


# ──────────────────── Bot Core ────────────────────

class MemeCoinBot:
    """Main bot orchestrator."""

    def __init__(self) -> None:
        self.scanner = DexScreenerScanner()
        self.security = SecurityChecker()
        self.engine = SimulationEngine()
        self.strategies = [
            MomentumStrategy(),
            VolumeBreakoutStrategy(),
            MicroSniperStrategy(),
        ]
        self._running = True

    async def run(self) -> None:
        """Main event loop."""
        logger.info("=" * 60)
        logger.info("🚀 MemeCoin HedgFund — Paper Trading Bot Started")
        logger.info(f"   Chain: {settings.TARGET_CHAIN}")
        logger.info(f"   Initial Balance: ${settings.INITIAL_BALANCE:,.2f}")
        logger.info(f"   Slippage: {settings.SLIPPAGE_PCT}%")
        logger.info(f"   Strategies: {[s.name for s in self.strategies]}")
        logger.info("=" * 60)

        cycle = 0
        while self._running:
            cycle += 1
            logger.info(f"\n{'─' * 40} Cycle {cycle} {'─' * 40}")

            try:
                await self._scan_and_trade_cycle()
            except Exception as exc:
                logger.error(f"Cycle {cycle} error: {exc}")

            # Update positions with simulated price changes
            self._simulate_price_movement()

            # Check exit signals for open positions
            await self._check_exit_signals()

            # Log stats
            stats = self.engine.get_stats()
            logger.info(
                f"[Stats] Equity=${stats['total_equity']:,.2f} | "
                f"PnL=${stats['total_pnl']:+,.2f} | "
                f"Trades={stats['total_trades']} | "
                f"Win={stats['win_rate']:.0f}% | "
                f"Open={stats['open_positions']}"
            )

            await asyncio.sleep(settings.SCAN_INTERVAL_SEC)

    async def _scan_and_trade_cycle(self) -> None:
        """One full scan → audit → evaluate → trade cycle."""

        # 1. Scan for tokens
        new_tokens = await self.scanner.scan_new_pairs()
        boosted_tokens = await self.scanner.scan_boosted_tokens()
        all_tokens = new_tokens + boosted_tokens

        if not all_tokens:
            logger.info("[Scanner] No new tokens found this cycle")
            return

        logger.info(f"[Scanner] Processing {len(all_tokens)} tokens concurrently...")

        # V2: Concurrent processing of up to 20 tokens per cycle
        batch = all_tokens[:20]
        
        # Helper to process a single token
        async def _process_token(token: TokenInfo) -> None:
            # 2. Security audit
            report, is_safe = await self.security.audit_and_check(token)
            self.engine.log_security_report(report)

            if not is_safe or not report.is_custom_risk_passed:
                logger.warning(
                    f"[Security] ❌ REJECTED {token.symbol} "
                    f"(risk={report.risk_score}): {'; '.join(report.flags)}"
                )
                return

            logger.info(f"[Security] ✅ PASSED {token.symbol} (risk={report.risk_score})")

            # 3. Generate market data for strategy evaluation
            market_data = _generate_synthetic_market_data(token)

            # 4. Evaluate strategies
            for strategy in self.strategies:
                signal = strategy.evaluate_entry(token, market_data)
                if signal and signal.signal_type == SignalType.BUY:
                    logger.info(
                        f"[Strategy] 📊 {strategy.name} → BUY {token.symbol}: "
                        f"{signal.reason}"
                    )
                    fill = self.engine.process_signal(
                        signal, balance_pct=strategy.position_size_pct
                    )
                    if fill:
                        logger.info(
                            f"[Trade] ✅ Bought {token.symbol} for "
                            f"${fill.net_cost_usd:.2f}"
                        )

        # Run audits and evaluations concurrently
        await asyncio.gather(*[_process_token(t) for t in batch])

    def _simulate_price_movement(self) -> None:
        """Simulate price changes for open positions."""
        price_map = {}
        for pos in self.engine.portfolio.positions.values():
            # Random walk: ~±5% per cycle
            change = random.gauss(0, 5) / 100
            new_price = pos.current_price * (1 + change)
            new_price = max(new_price, pos.entry_price * 0.01)
            price_map[pos.token_address] = new_price

        if price_map:
            self.engine.update_prices(price_map)

    async def _check_exit_signals(self) -> None:
        """Check exit conditions for all open positions."""
        positions_snapshot = list(self.engine.portfolio.positions.items())

        for pos_id, pos in positions_snapshot:
            # Generate simple market data for exit evaluation
            market_data = pd.DataFrame({
                "timestamp": [datetime.now(timezone.utc)],
                "price": [pos.current_price],
                "volume": [1000],
            })

            for strategy in self.strategies:
                if strategy.name == pos.strategy_name:
                    signal = strategy.evaluate_exit(pos, market_data)
                    if signal and signal.signal_type == SignalType.SELL:
                        logger.info(
                            f"[Strategy] 📉 {strategy.name} → SELL "
                            f"{pos.token_symbol}: {signal.reason}"
                        )
                        fill = self.engine.execute_sell(pos_id, pos.current_price)
                        if fill:
                            logger.info(
                                f"[Trade] ✅ Sold {pos.token_symbol} for "
                                f"${fill.net_cost_usd:.2f}"
                            )
                    break

    async def stop(self) -> None:
        """Gracefully stop the bot."""
        self._running = False
        await self.scanner.close()
        await self.security.close()
        logger.info("🛑 Bot stopped gracefully")


# ──────────────────── Entry Point ────────────────────

def main() -> None:
    bot = MemeCoinBot()

    # Launch dashboard in a background thread
    dash_app = create_app(bot.engine)
    dash_thread = threading.Thread(
        target=lambda: dash_app.run(
            host=settings.DASHBOARD_HOST,
            port=settings.DASHBOARD_PORT,
            debug=False,
        ),
        daemon=True,
    )
    dash_thread.start()
    logger.info(
        f"📊 Dashboard running at http://{settings.DASHBOARD_HOST}:{settings.DASHBOARD_PORT}"
    )

    # Handle graceful shutdown
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    def shutdown_handler(*_):
        logger.info("Received shutdown signal...")
        loop.call_soon_threadsafe(lambda: asyncio.ensure_future(bot.stop()))

    try:
        signal.signal(signal.SIGINT, shutdown_handler)
        signal.signal(signal.SIGTERM, shutdown_handler)
    except (ValueError, OSError):
        pass  # signals may fail in threads on Windows

    try:
        loop.run_until_complete(bot.run())
    except KeyboardInterrupt:
        logger.info("KeyboardInterrupt received")
        loop.run_until_complete(bot.stop())
    finally:
        loop.close()


if __name__ == "__main__":
    main()
