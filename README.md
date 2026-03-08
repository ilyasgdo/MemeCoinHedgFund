# 🚀 MemeCoin HedgFund — Paper Trading Bot

A comprehensive, modular memecoin trading bot focused on **real-time simulation (paper trading)** with live scanning, anti-scam security auditing, multi-strategy evaluation, and a web dashboard.

> ⚠️ **PAPER TRADING ONLY** — No real funds are at risk. This is a simulation environment.

---

## Architecture

```
Scanner (DexScreener)          ← detects new coins & volume spikes  
    ↓  
Security Checker (GoPlusLabs)  ← audits contracts, scores risk  
    ↓  
Strategy Engine                ← evaluates entry/exit signals  
    ↓  
Simulation Engine              ← paper trades with slippage & gas  
    ↓  
Dashboard (Dash/Plotly)        ← live web UI at localhost:8050  
```

## Features

| Module | Description |
|---|---|
| **Scanner** | Polls DexScreener for new token profiles, boosted/trending tokens, and pair details |
| **Security Checker** | GoPlusLabs integration — detects honeypots, mint authority, unlocked liquidity, high taxes, whale concentration |
| **Momentum Strategy** | Low risk — EMA-20 crossover + RSI filter, 3% stop-loss, 8% trailing take-profit |
| **Volume Breakout Strategy** | Medium risk — 3× volume spike + RSI cross above 30, exits on RSI > 75 or 5% drop |
| **Micro-Cap Sniper** | High risk — instant entry on micro-cap tokens (< $500k), 2× TP / −30% SL |
| **Simulation Engine** | Paper-trading with realistic slippage and gas fees, PnL tracking, equity curves |
| **Dashboard** | Dark-themed Dash app — portfolio overview, positions, trade history, security log |

---

## Quick Start

### 1. Install Dependencies

```bash
cd MemeCoinHedgFund
pip install -r requirements.txt
```

### 2. Configure (optional)

Copy and edit the `.env` file:

```bash
cp .env.example .env
```

Key settings:

| Variable | Default | Description |
|---|---|---|
| `INITIAL_BALANCE` | 10000 | Starting paper balance in USD |
| `SLIPPAGE_PCT` | 1.0 | Simulated slippage percentage |
| `GAS_FEE_USD` | 0.01 | Simulated gas fee per trade (USD) |
| `SCAN_INTERVAL_SEC` | 15 | Seconds between scan cycles |
| `TARGET_CHAIN` | solana | Target blockchain |
| `DASHBOARD_PORT` | 8050 | Dashboard web server port |

### 3. Run the Bot

```bash
python main.py
```

This will:
- Start the scanner → security → strategy → simulation loop
- Launch the dashboard at **http://localhost:8050**
- Log all activity to the console

### 4. Open the Dashboard

Navigate to [http://localhost:8050](http://localhost:8050) in your browser.

You'll see:
- 💰 **Portfolio metrics** — balance, equity, PnL, win rate
- 📈 **Equity curve** chart
- 📋 **Active positions** with live PnL
- 📜 **Trade history** table
- 🛡️ **Security audit log** — all scanned tokens with risk scores

---

## Running Tests

```bash
python -m pytest tests/ -v
```

| Test File | Coverage |
|---|---|
| `test_security.py` | Risk scoring, flag detection, threshold checks |
| `test_strategies.py` | Entry/exit signals for all 3 strategies |
| `test_simulation.py` | Buy/sell execution, slippage, fees, PnL, portfolio invariants |

---

## Project Structure

```
├── config/
│   └── settings.py            # Pydantic settings from .env
├── models/
│   └── schemas.py             # All data classes (Token, Position, Portfolio, etc.)
├── scanner/
│   └── dexscreener.py         # DexScreener API poller
├── security/
│   └── checker.py             # GoPlusLabs auditor + risk scoring
├── strategies/
│   ├── base.py                # Abstract Strategy class
│   ├── momentum.py            # Low-risk EMA + trailing stop
│   ├── volume_breakout.py     # Medium-risk volume spike + RSI
│   └── micro_sniper.py        # High-risk micro-cap sniping
├── simulation/
│   └── engine.py              # Paper-trading engine
├── dashboard/
│   └── app.py                 # Dash web dashboard
├── tests/
│   ├── test_security.py
│   ├── test_strategies.py
│   └── test_simulation.py
├── main.py                    # Orchestrator entry point
├── requirements.txt
├── .env / .env.example
└── README.md                  ← you are here
```

---

## Tech Stack

- **Python 3.11+**, `asyncio`, `httpx`, `pandas`, `numpy`
- **ta** — technical indicators
- **Dash + Plotly** — interactive web dashboard
- **pydantic-settings** — typed config from `.env`
- **loguru** — structured logging
- **pytest** — async-aware testing

## APIs Used (Free Tier, No Key Required)

- **DexScreener** — token profiles, boosted tokens, pair data
- **GoPlusLabs** — smart contract security audits

---

## License

MIT
