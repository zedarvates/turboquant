# ⚡ TurboQuant — Agent de Trading Autonome

[![Audit Health](https://img.shields.io/badge/audit%20health-90%25%20(A)-green)](https://github.com/zedarvates/turboquant)
[![Audit Profile](https://img.shields.io/badge/profile-trading-blue)](https://github.com/zedarvates/turboquant)
[![Findings](https://img.shields.io/badge/findings-0%20critiques-brightgreen)](https://github.com/zedarvates/turboquant)

Agent de trading autonome en paper mode — ccxt Binance, RSI/MACD/SMA, SQLite WAL, MCP bridge 4 tools.

## 📊 Dernier Audit (profil trading)

| Date | Pipeline | Health | Findings | Critiques | Actions |
|------|----------|--------|----------|-----------|---------|
| 2026-06-10 | Mousquetaires (trading) | **90/100 (A)** | 4 | 0 | P1-P3 appliqués ✅ |
| 2026-06-09 | Botte Secrète P0-P14 | 80/100 (B) | 21 | 0 | Faux positifs |

### Corrections appliquées (2026-06-10)

- ✅ **P1** — `clientOrderId` UUID dans `create_order()` → évite les ordres doublons
- ✅ **P2** — Jitter + exponential backoff sur rate limiting
- ✅ **P3** — Banner `[PAPER MODE]` visible dans le CLI
- ✅ **P4** — Helper `_send()` extrait dans le bridge (DRY)

## 🚀 Quick Start

```bash
cd turboquant
pip install -e .
python3 turboquant-cli.py analyze
```

## 🧱 Stack

- **Exchange** : Binance (ccxt) — paper mode
- **Indicateurs** : RSI, MACD, SMA, Bollinger Bands
- **Base** : SQLite (WAL mode)
- **Bridge** : MCP (4 tools: analyze, portfolio, history, cycle)
- **Audit** : [Mousquetaires](https://github.com/zedarvates/botte-secrete) + profil trading


---

[![Donate](https://img.shields.io/badge/☕%20Soutenir-BTC%20%7C%20ETH-orange)](DONATE.md)