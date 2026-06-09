# ⚡ TurboQuant — Agent de Trading Autonome

[![Audit Health](https://img.shields.io/badge/audit%20health-80%25%20(B)-brightgreen)](https://github.com/zedarvates/botte-secrete)
[![Findings](https://img.shields.io/badge/findings-0%20critiques-blue)](https://github.com/zedarvates/botte-secrete)
[![Audited by](https://img.shields.io/badge/audited%20by-Botte%20Secrète-purple)](https://github.com/zedarvates/botte-secrete)

Agent de trading autonome en paper mode — ccxt Binance, RSI/MACD/SMA, SQLite WAL, MCP bridge.

## 📊 Dernier Audit

| Date | Pipeline | Health | Findings | Critiques |
|------|----------|--------|----------|-----------|
| 2026-06-09 | Botte Secrète P0-P14 | 80/100 (B) | 21 | 0 |

> Les 21 findings sont des faux positifs : fonctions appelées en interne ou via MCP bridge. Aucun bug réel détecté.

## 🚀 Quick Start

```bash
cd turboquant
pip install -e .
python3 -m turboquant.trading --paper
```

## 🧱 Stack

- **Exchange** : Binance (ccxt) — paper mode
- **Indicateurs** : RSI, MACD, SMA, Bollinger Bands
- **Base** : SQLite (WAL mode)
- **Bridge** : MCP (4 tools)
- **Audit** : [Botte Secrète](https://github.com/zedarvates/botte-secrete)
