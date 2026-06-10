# TurboQuant — Trading Agent Implementation Plan

> **Goal:** Build an autonomous trading agent using ccxt + pandas, orchestrated by Hermes, deployable as a LaborX portfolio piece for the Binance AI Agent Platform Engineer position.

**Architecture:**
- Hermes skill triggers analysis via cron (every 15min-1h)
- ccxt fetches market data from Binance (paper mode first)
- Pandas/numpy compute technical indicators (RSI, MACD, SMA, BB)
- Hermes LLM makes trading decisions based on analysis
- SQLite WAL for trade log + performance tracking
- MCP bridge exposes tools to query portfolio, open positions, P&L

**Tech Stack:** Python, ccxt, pandas, numpy, sqlite3, Hermes skills, MCP bridge

---

## Task 1: Create project structure

**Objective:** Set up the project directory and config

**Files:**
- Create: `~/projects/turboquant/config.toml`
- Create: `~/projects/turboquant/turboquant/__init__.py`
- Create: `~/projects/turboquant/turboquant/exchange.py`
- Create: `~/projects/turboquant/turboquant/analysis.py`
- Create: `~/projects/turboquant/turboquant/engine.py`
- Create: `~/projects/turboquant/turboquant/db.py`

**Steps:**
1. mkdir -p ~/projects/turboquant/turboquant
2. Create config.toml with exchange settings, pairs, intervals, strategy params
3. Create __init__.py with version

## Task 2: Database layer (SQLite WAL)

**Objective:** Store trades, signals, performance metrics

**Files:**
- Create: `~/projects/turboquant/turboquant/db.py`

**Schema:**
- `signals`: id, pair, timestamp, indicator, value, signal (buy/sell/hold), confidence
- `trades`: id, pair, side, entry_price, exit_price, quantity, entry_time, exit_time, pnl, status
- `positions`: pair, side, entry_price, quantity, current_price, unrealized_pnl

**Constraints:**
- SQLite WAL mode (performance + concurrency)
- Indexes on pair + timestamp

## Task 3: Exchange connector

**Objective:** Connect to Binance via ccxt (paper trading only)

**Files:**
- Create: `~/projects/turboquant/turboquant/exchange.py`

**Features:**
- ccxt.binance() for market data
- Paper trading backend (no real orders)
- fetch_ohlcv(pair, timeframe, limit)
- fetch_balance()
- create_order(side, type, amount, price) -> simulated
- get_positions()

**Limits:**
- API rate limiting (1200 req/min for Binance)
- Paper mode ONLY — never connect real funds

## Task 4: Technical analysis module

**Objective:** Compute trading indicators using pandas/numpy

**Files:**
- Create: `~/projects/turboquant/turboquant/analysis.py`

**Indicators (Phase 1):**
- SMA (Simple Moving Average) — 20, 50, 200 periods
- RSI (Relative Strength Index) — 14 periods
- MACD (Moving Average Convergence Divergence)
- Bollinger Bands (20, 2 std)

**Output:** Signal dict per pair with direction (buy/sell/hold), confidence %, reasoning

## Task 5: Trading engine

**Objective:** Orchestrate analysis → decision → execution loop

**Files:**
- Create: `~/projects/turboquant/turboquant/engine.py`

**Flow:**
1. Fetch OHLCV data for configured pairs
2. Run technical analysis
3. Apply strategy rules (RSI < 30 → buy, RSI > 70 → sell, crossovers)
4. LLM reviews signals + market context → final decision
5. Execute order (paper) via engine
6. Log to DB
7. Return summary

**Risk Management (built-in):**
- Max position size (% of portfolio)
- Stop-loss (configurable %)
- Max concurrent positions
- Daily loss limit (paper only)

## Task 6: Hermes skill

**Objective:** Create a Hermes skill to control the trading agent

**Files:**
- Create: `~/.hermes/skills/trading/turboquant/SKILL.md`
- Create: `~/.hermes/skills/trading/turboquant/scripts/trade_agent.py`

**Hermes tool functions:**
- `turboquant_analyze` — run analysis on all pairs, return signal summary
- `turboquant_portfolio` — show current positions, P&L
- `turboquant_history` — show trade history
- `turboquant_execute` — execute a specific trade signal

**Cron job:** every 30min during market hours (configurable)

## Task 7: MCP bridge (optional Phase 1)

**Objective:** Expose trading tools via MCP for agent use

**Files:**
- Create: `~/.hermes/mcp_bridges/turboquant_bridge.py`

**MCP tools:**
- `turboquant_analyze` — run analysis, get recommendations
- `turboquant_status` — portfolio + P&L summary

## Task 8: LaborX update

**Objective:** Update cover letter with working agent demo

**Steps:**
1. Run agent for 24h of simulated trading
2. Capture screenshots of analysis + trades
3. Update `cover-letter-binance.md` with results
4. Submit on LaborX

---

## Execution

Use `subagent-driven-development` — one subagent per task with two-stage review.
Each task builds on the previous one. Test after each task.
