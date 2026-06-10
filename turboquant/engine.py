"""TurboQuant — Trading engine (analysis → decision → execution)"""
import logging, time, os
from pathlib import Path
from datetime import datetime, timezone

logger = logging.getLogger("turboquant.engine")

from . import db
from .exchange import PaperExchange
from .analysis import analyze_pair, analyze_multi, _load_config


class TradingEngine:
    """Orchestrates market data → analysis → decision → execution."""

    def __init__(self, config_path=None):
        self.cfg = _load_config() if not config_path else {}
        self.exchange = PaperExchange(config_path)
        db.init_db()
        self.pairs = self.cfg.get("pairs", {}).get("symbols", ["BTC/USDT", "ETH/USDT", "SOL/USDT"])
        self.primary_tf = self.cfg.get("timeframes", {}).get("primary", "1h")
        self.strat_cfg = self.cfg.get("strategy", {})

    def run_cycle(self):
        """Full analysis → decision → execution cycle for all pairs."""
        logger.info("Starting analysis cycle for %d pairs", len(self.pairs))
        results = []

        for pair in self.pairs:
            try:
                result = self._process_pair(pair)
                results.append(result)
            except Exception as e:
                logger.error("Error processing %s: %s", pair, e)
                results.append({"pair": pair, "signal": "hold", "error": str(e)})

        # Risk: check total exposure
        positions = self.exchange.get_positions()
        balance = self.exchange.fetch_balance()
        exposure = balance.get("holdings_value", 0) / balance.get("total", 1) * 100 if balance.get("total", 0) > 0 else 0
        max_exposure = self.strat_cfg.get("max_position_pct", 10) * self.strat_cfg.get("max_concurrent", 3)

        summary = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "pairs_analyzed": len(self.pairs),
            "signals": results,
            "positions": positions,
            "balance": balance,
            "exposure_pct": round(exposure, 1),
            "max_exposure_pct": max_exposure,
        }
        logger.info("Cycle complete: %d/%d signals", sum(1 for r in results if r.get("signal") != "hold"), len(results))
        return summary

    def _process_pair(self, pair):
        """Run analysis + optional trade execution for one pair."""
        df = self.exchange.fetch_ohlcv(pair, self.primary_tf, limit=100)
        if df is None or (hasattr(df, "empty") and df.empty):
            return {"pair": pair, "signal": "hold", "reason": "No data"}

        analysis = analyze_pair(df, pair, self.cfg)
        signal = analysis.get("signal", "hold")
        confidence = analysis.get("confidence", 0)
        price = analysis.get("last_price") or self.exchange.get_current_price(pair)

        # Log signal to DB
        db.log_signal(pair, "composite", price, signal, confidence / 100)

        # Only act on buy/sell with confidence >= 60
        if signal in ("buy", "sell") and confidence >= 60:
            order = self._execute_if_safe(pair, signal, price)
            analysis["order"] = order
        else:
            # Still update position price
            db.update_position(pair, price)

        return analysis

    def _execute_if_safe(self, pair, side, price):
        """Check risk limits before executing."""
        positions = self.exchange.get_positions()
        balance = self.exchange.fetch_balance()

        # Check max concurrent
        max_pos = self.strat_cfg.get("max_concurrent", 3)
        if len(positions) >= max_pos and side == "buy":
            # Close worst performer to free up slot
            worst = min(positions, key=lambda p: p.get("pnl_pct", 0))
            logger.info("Max positions reached. Considering closing %s (%.1f%%)", worst["pair"], worst.get("pnl_pct", 0))

        # Check stop-loss for existing positions
        for pos in positions:
            if pos["pair"] == pair and pos.get("pnl_pct", 0) <= -self.strat_cfg.get("stop_loss_pct", 5):
                logger.warning("Stop-loss triggered for %s (%.1f%%)", pair, pos["pnl_pct"])
                order = self.exchange.create_order("sell", pair, amount=pos["amount"])
                trade_id = None
                for t in db.get_trade_history(limit=100):
                    if t["pair"] == pair and t["status"] == "open":
                        trade_id = t["id"]
                        break
                if trade_id:
                    db.close_trade(trade_id, price)
                return {"action": "stop_loss", **order}

        # Execute
        order = self.exchange.create_order(side, pair)
        if order.get("status") == "rejected":
            logger.warning("Order rejected: %s %s — %s", side, pair, order.get("error"))
            return order

        # Log trade to DB
        trade_id = db.open_trade(pair, side, price, order.get("filled", 0))
        return {"action": side, "trade_id": trade_id, **order}

    def analyze(self, pairs=None):
        """Analysis only, no execution. Returns signals."""
        targets = pairs or self.pairs
        dfs = {}
        for pair in targets:
            df = self.exchange.fetch_ohlcv(pair, self.primary_tf, limit=100)
            if df is not None:
                dfs[pair] = df
        return analyze_multi(dfs, self.cfg)

    def portfolio(self):
        """Return current portfolio status."""
        return {
            "balance": self.exchange.fetch_balance(),
            "positions": self.exchange.get_positions(),
            "performance": db.get_performance(),
        }

    def history(self, limit=50):
        """Return trade history."""
        return db.get_trade_history(limit)


def send_telegram(message: str, config_path: str = None) -> bool:
    """Send an alert via Telegram bot."""
    import tomllib, urllib.request, urllib.parse
    path = Path(config_path or Path(__file__).resolve().parent.parent / "config.toml")
    if not path.exists():
        return False
    with open(path, "rb") as f:
        cfg = tomllib.load(f)
    tg = cfg.get("telegram", {})
    if not tg.get("enabled", False) or not tg.get("bot_token") or not tg.get("chat_id"):
        return False
    try:
        url = f"https://api.telegram.org/bot{tg['bot_token']}/sendMessage"
        data = urllib.parse.urlencode({"chat_id": tg["chat_id"], "text": message, "parse_mode": "HTML"}).encode()
        urllib.request.urlopen(url, data, timeout=10)
        return True
    except:
        return False


def run_once(config_path: str = None) -> dict:
    """Run one analysis + trading cycle. For cron usage."""
    cfg_path = config_path or str(Path(__file__).resolve().parent.parent / "config.toml")
    engine = TradingEngine(cfg_path)
    result = engine.run_cycle()
    alerts = []
    for sig in result.get("signals", []):
        signal = sig.get("signal", "hold")
        pair = sig.get("pair", "?")
        if signal in ("buy", "sell"):
            alerts.append(
                f"🔔 <b>TURBOQUANT</b> - {pair}\n"
                f"Signal: {signal}\n"
                f"Prix: ${sig.get('last_price', 0):.2f}\n"
                f"Confiance: {sig.get('confidence', 0)}%"
            )
    if alerts:
        msg = "\n\n".join(alerts)
        send_telegram(msg, cfg_path)
        print(msg)
    perf = engine.portfolio().get("performance", {})
    balance = engine.portfolio().get("balance", {})
    print(f"📊 Portfolio: ${balance.get('total', 0):.2f} | P&L: {perf.get('total_pnl', 0):+.2f} | Win Rate: {perf.get('win_rate', 0):.0f}%")
    return result
