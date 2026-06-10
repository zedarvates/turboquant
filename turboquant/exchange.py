"""TurboQuant — Exchange connector (ccxt Binance, paper trading)"""
import logging, os, time, random, threading, uuid
from pathlib import Path

logger = logging.getLogger("turboquant.exchange")

try:
    import ccxt
except ImportError:
    ccxt = None
    logger.warning("ccxt not installed. Run: pip install ccxt")

try:
    import pandas as pd
except ImportError:
    pd = None
    logger.warning("pandas not installed. Run: pip install pandas")


def _load_config():
    """Read config.toml, return dict."""
    import tomllib
    path = Path(__file__).resolve().parent.parent / "config.toml"
    if not path.exists():
        logger.warning("config.toml not found at %s, using defaults", path)
        return {}
    with open(path, "rb") as f:
        return tomllib.load(f)


class PaperExchange:
    """Paper trading wrapper around ccxt. Fetches real market data, simulates orders."""

    def __init__(self, config_path=None):
        cfg = _load_config()
        ex_cfg = cfg.get("exchange", {})
        pairs_cfg = cfg.get("pairs", {})
        self.symbols = pairs_cfg.get("symbols", ["BTC/USDT", "ETH/USDT", "SOL/USDT"])
        self._lock = threading.Lock()
        self._balance = {"USDT": 10_000.0}
        self._holdings = {}  # symbol -> {"amount": float, "avg_price": float}

        if ccxt is None:
            self._exchange = None
            logger.error("ccxt not available — exchange disabled")
            return

        exchange_name = ex_cfg.get("name", "binance")
        is_paper = ex_cfg.get("paper", True)
        try:
            exchange_class = getattr(ccxt, exchange_name)
            api_key = ex_cfg.get("api_key", "")
            api_secret = ex_cfg.get("api_secret", "")
            
            if is_paper or not (api_key and api_secret):
                self._exchange = exchange_class({
                    "enableRateLimit": True,
                    "options": {"defaultType": "spot"},
                })
                logger.info("Connected to %s (paper mode)", exchange_name)
            else:
                self._exchange = exchange_class({
                    "enableRateLimit": True,
                    "apiKey": api_key,
                    "secret": api_secret,
                    "options": {"defaultType": "spot"},
                })
                logger.info("Connected to %s (REAL mode)", exchange_name)
        except Exception as e:
            self._exchange = None
            logger.error("Failed to init %s: %s", exchange_name, e)

    def fetch_ohlcv(self, pair, timeframe="1h", limit=100):
        """Return DataFrame with columns: timestamp, open, high, low, close, volume."""
        if self._exchange is None:
            return self._mock_ohlcv(pair, limit)
        try:
            raw = self._exchange.fetch_ohlcv(pair, timeframe, limit=limit)
            self._rate_retries = 0  # reset on success
            if pd is None:
                return raw
            df = pd.DataFrame(raw, columns=["timestamp", "open", "high", "low", "close", "volume"])
            df["timestamp"] = pd.to_datetime(df["timestamp"], unit="ms")
            return df
        except ccxt.RateLimitExceeded:
            delay = 10 * (2 ** getattr(self, '_rate_retries', 0)) + random.uniform(0, 5)
            self._rate_retries = getattr(self, '_rate_retries', 0) + 1
            logger.warning("Rate limited on %s, sleeping %.1fs (retry %d)", pair, delay, self._rate_retries)
            time.sleep(delay)
            return self.fetch_ohlcv(pair, timeframe, limit)
        except Exception as e:
            logger.error("fetch_ohlcv(%s): %s", pair, e)
            return self._mock_ohlcv(pair, limit)

    def _mock_ohlcv(self, pair, limit):
        """Fallback OHLCV when exchange unavailable."""
        import random as r
        r.seed(hash(pair) + int(time.time()) // 3600)
        base = 60_000 if "BTC" in pair else 3_000 if "ETH" in pair else 150
        rows = []
        for i in range(limit):
            o = base + (i * 0.1) + r.uniform(-base * 0.02, base * 0.02)
            c = o + r.uniform(-base * 0.01, base * 0.01)
            rows.append({
                "timestamp": int((time.time() - (limit - i) * 3600) * 1000),
                "open": o, "high": max(o, c) * 1.002, "low": min(o, c) * 0.998,
                "close": c, "volume": r.uniform(100, 1000),
            })
        if pd is not None:
            return pd.DataFrame(rows)
        return rows

    def get_current_price(self, pair):
        """Get latest price for a pair."""
        if self._exchange:
            try:
                ticker = self._exchange.fetch_ticker(pair)
                return ticker["last"]
            except Exception:
                pass
        # Fallback: use mock
        df = self._mock_ohlcv(pair, 1)
        return df.iloc[-1]["close"] if hasattr(df, "iloc") else df[-1]["close"]

    def fetch_balance(self):
        """Return dict with total USDT value of paper portfolio."""
        total = self._balance.get("USDT", 0)
        holdings_value = 0
        for sym, holding in self._holdings.items():
            price = self.get_current_price(sym)
            holdings_value += holding["amount"] * price
        return {
            "free_usdt": round(self._balance.get("USDT", 0), 2),
            "holdings_value": round(holdings_value, 2),
            "total": round(total + holdings_value, 2),
        }

    def create_order(self, side, pair, type="market", amount=None, price=None):
        """Simulate an order. Returns dict with id, status, filled, price, cost."""
        with self._lock:
            current_price = self.get_current_price(pair)
            if amount is None:
                # Default: use 10% of USDT balance
                usdt_balance = self._balance.get("USDT", 0)
                amount = round((usdt_balance * 0.1) / current_price, 6) if usdt_balance > 0 else 0

            fee_rate = 0.001  # 0.1% Binance standard

            if side == "buy":
                cost = amount * current_price
                fee = cost * fee_rate
                if cost + fee > self._balance.get("USDT", 0):
                    return {"error": "Insufficient USDT balance", "status": "rejected"}
                self._balance["USDT"] -= cost + fee
                if pair in self._holdings:
                    old = self._holdings[pair]
                    total_qty = old["amount"] + amount
                    total_cost = old["amount"] * old["avg_price"] + cost
                    self._holdings[pair] = {"amount": total_qty, "avg_price": total_cost / total_qty}
                else:
                    self._holdings[pair] = {"amount": amount, "avg_price": current_price}
            elif side == "sell":
                holding = self._holdings.get(pair, {"amount": 0})
                if holding["amount"] < amount:
                    return {"error": "Insufficient position", "status": "rejected"}
                proceeds = amount * current_price
                fee = proceeds * fee_rate
                self._balance["USDT"] += proceeds - fee
                holding["amount"] -= amount
                if holding["amount"] <= 0:
                    del self._holdings[pair]

            order = {
                "id": f"paper_{uuid.uuid4().hex[:12]}_{int(time.time()*1000)}",
                "status": "closed",
                "side": side,
                "pair": pair,
                "filled": amount,
                "price": current_price,
                "cost": round(amount * current_price, 2),
                "fee": round(amount * current_price * fee_rate, 2),
            }
            logger.info("Paper order: %s %s %s @ %.2f", side, amount, pair, current_price)
            return order

    def get_positions(self):
        """Return list of open positions with current value."""
        positions = []
        for sym, holding in self._holdings.items():
            price = self.get_current_price(sym)
            positions.append({
                "pair": sym,
                "amount": holding["amount"],
                "avg_price": holding["avg_price"],
                "current_price": price,
                "value": round(holding["amount"] * price, 2),
                "pnl": round((price - holding["avg_price"]) * holding["amount"], 2),
                "pnl_pct": round((price / holding["avg_price"] - 1) * 100, 2),
            })
        return positions
