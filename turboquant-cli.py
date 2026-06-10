#!/usr/bin/env python3
"""turboquant-cli.py — CLI entry point for TurboQuant.
Usage:
  python3 turboquant-cli.py analyze      # One-shot analysis + trade cycle
  python3 turboquant-cli.py portfolio    # Show portfolio state
  python3 turboquant-cli.py history      # Show trade history
"""
import sys, json
from pathlib import Path

sys.path.insert(0, str(Path.home() / "projects/turboquant"))
from turboquant.engine import TradingEngine, run_once
from turboquant.db import get_trade_history, get_performance


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return

    cmd = sys.argv[1]

    # Detect paper mode
    try:
        import tomllib
        config_path = Path.home() / "projects" / "turboquant" / "config.toml"
        with open(config_path, "rb") as f:
            cfg = tomllib.load(f)
        is_paper = cfg.get("exchange", {}).get("paper", True)
        if is_paper:
            print("⚠️  [PAPER MODE] — Aucun ordre réel n'est envoyé.")
    except Exception:
        pass

    if cmd == "analyze":
        result = run_once()
        print(json.dumps(result, indent=2, default=str))

    elif cmd == "portfolio":
        e = TradingEngine()
        p = e.portfolio()
        balance = p.get("balance", {})
        positions = p.get("positions", [])
        perf = p.get("performance", {})
        print(f"Balance: {json.dumps(balance, indent=2)}")
        print(f"Positions ouvertes: {len(positions)}")
        print(f"P&L Total: {perf.get('total_pnl', 0):.2f}")
        print(f"Win Rate: {perf.get('win_rate', 0):.0%}")

    elif cmd == "history":
        trades = get_trade_history(20)
        print(f"Dernieres {len(trades)} trades:")
        for t in trades:
            print(f"  {t.get('pair','?')} {t.get('side','?')} @ {t.get('entry_price',0):.2f} PnL:{t.get('pnl',0):+.2f}")

    elif cmd == "cron":
        """Mode cron: analyse + trade + silence si rien a signaler."""
        result = run_once()
        signals = sum(1 for v in result.get("signals", {}).values() if v.get("signal") in ("buy","sell"))
        if signals == 0:
            print("Tout stable, aucun signal aujourd'hui.")

    else:
        print(f"Commande inconnue: {cmd}")
        print(__doc__)


if __name__ == "__main__":
    main()
