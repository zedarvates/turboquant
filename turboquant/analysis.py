"""TurboQuant — Technical analysis module (pandas/numpy indicators)"""
import logging, math
from pathlib import Path

logger = logging.getLogger("turboquant.analysis")

try:
    import pandas as pd
    import numpy as np
except ImportError:
    pd = np = None
    logger.warning("pandas/numpy not available")


def _load_config():
    import tomllib
    path = Path(__file__).resolve().parent.parent / "config.toml"
    if not path.exists():
        return {}
    with open(path, "rb") as f:
        return tomllib.load(f)


def sma(df, period=20):
    """Simple Moving Average"""
    if df is None or len(df) < period:
        return None
    return df["close"].rolling(window=period).mean()


def rsi(df, period=14):
    """Relative Strength Index"""
    if df is None or len(df) < period + 1:
        return None
    delta = df["close"].diff()
    gain = delta.where(delta > 0, 0).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    rs = gain / loss.replace(0, np.nan) if np is not None else gain / loss.replace(0, float("nan"))
    rsi_series = 100 - (100 / (1 + rs))
    return rsi_series


def macd(df, fast=12, slow=26, signal=9):
    """MACD: MACD line, signal line, histogram"""
    if df is None or len(df) < slow + signal:
        return None, None, None
    ema_fast = df["close"].ewm(span=fast, adjust=False).mean()
    ema_slow = df["close"].ewm(span=slow, adjust=False).mean()
    macd_line = ema_fast - ema_slow
    signal_line = macd_line.ewm(span=signal, adjust=False).mean()
    histogram = macd_line - signal_line
    return macd_line, signal_line, histogram


def bollinger_bands(df, period=20, std_dev=2):
    """Bollinger Bands: middle, upper, lower"""
    if df is None or len(df) < period:
        return None, None, None
    middle = sma(df, period)
    std = df["close"].rolling(window=period).std()
    upper = middle + (std * std_dev)
    lower = middle - (std * std_dev)
    return middle, upper, lower


def analyze_pair(df, pair, config=None):
    """Run full analysis on a pair's OHLCV data. Return signal dict."""
    if config is None:
        config = _load_config()
    strat = config.get("strategy", {})

    if df is None or len(df) < 50:
        return {"pair": pair, "signal": "hold", "confidence": 0, "reason": "Insufficient data"}

    last_close = df["close"].iloc[-1]
    signals = []
    confidences = []

    # ── RSI ──
    rsi_val = rsi(df, strat.get("rsi_period", 14))
    if rsi_val is not None:
        rsi_last = rsi_val.iloc[-1]
        if pd.notna(rsi_last):
            if rsi_last < strat.get("rsi_oversold", 30):
                signals.append("buy")
                confidences.append(min(90, max(50, (30 - rsi_last) * 2)))
            elif rsi_last > strat.get("rsi_overbought", 70):
                signals.append("sell")
                confidences.append(min(90, max(50, (rsi_last - 70) * 2)))
            else:
                signals.append("hold")
                confidences.append(30)

    # ── SMA crossover ──
    sma_fast = sma(df, strat.get("sma_fast", 20))
    sma_slow = sma(df, strat.get("sma_slow", 50))
    if sma_fast is not None and sma_slow is not None and len(sma_fast) > 1 and len(sma_slow) > 1:
        prev_fast, curr_fast = sma_fast.iloc[-2], sma_fast.iloc[-1]
        prev_slow, curr_slow = sma_slow.iloc[-2], sma_slow.iloc[-1]
        if pd.notna(prev_fast) and pd.notna(curr_fast) and pd.notna(prev_slow) and pd.notna(curr_slow):
            if prev_fast <= prev_slow and curr_fast > curr_slow:  # Golden cross
                signals.append("buy")
                confidences.append(75)
            elif prev_fast >= prev_slow and curr_fast < curr_slow:  # Death cross
                signals.append("sell")
                confidences.append(75)
            else:
                signals.append("hold")
                confidences.append(20)

    # ── MACD ──
    macd_line, macd_signal, macd_hist = macd(df,
                                              strat.get("macd_fast", 12),
                                              strat.get("macd_slow", 26),
                                              strat.get("macd_signal", 9))
    if macd_line is not None:
        if macd_hist is not None and len(macd_hist) > 1:
            prev_hist = macd_hist.iloc[-2]
            curr_hist = macd_hist.iloc[-1]
            if pd.notna(prev_hist) and pd.notna(curr_hist):
                if prev_hist <= 0 and curr_hist > 0:  # Bullish crossover
                    signals.append("buy")
                    confidences.append(70)
                elif prev_hist >= 0 and curr_hist < 0:  # Bearish crossover
                    signals.append("sell")
                    confidences.append(70)
                else:
                    signals.append("hold")
                    confidences.append(20)

    # ── Bollinger Bands ──
    bb_mid, bb_upper, bb_lower = bollinger_bands(df, strat.get("sma_fast", 20))
    if bb_lower is not None and bb_upper is not None:
        if pd.notna(bb_lower.iloc[-1]) and pd.notna(bb_upper.iloc[-1]):
            if last_close <= bb_lower.iloc[-1]:
                signals.append("buy")
                confidences.append(65)
            elif last_close >= bb_upper.iloc[-1]:
                signals.append("sell")
                confidences.append(65)

    # ── Aggregate ──
    if not signals:
        return {"pair": pair, "signal": "hold", "confidence": 50, "reason": "No signal triggered"}

    buy_score = sum(c for s, c in zip(signals, confidences) if s == "buy") if "buy" in signals else 0
    sell_score = sum(c for s, c in zip(signals, confidences) if s == "sell") if "sell" in signals else 0
    sell_count = signals.count("sell")
    buy_count = signals.count("buy")

    if buy_count > sell_count or (buy_count == sell_count and buy_score > sell_score):
        final_signal = "buy"
        confidence = min(95, buy_score // (buy_count or 1))
    elif sell_count > buy_count or (buy_count == sell_count and sell_score > buy_score):
        final_signal = "sell"
        confidence = min(95, sell_score // (sell_count or 1))
    else:
        final_signal = "hold"
        confidence = 50

    reason_parts = []
    if final_signal == "buy":
        if any("RSI" in str(s) for s in signals):
            reason_parts.append(f"RSI oversold ({rsi_last:.1f})")
        if sell_count == 0 and buy_count > 0:
            reason_parts.append(f"{buy_count} bullish indicators")
    elif final_signal == "sell":
        if any("RSI" in str(s) for s in signals):
            reason_parts.append(f"RSI overbought ({rsi_last:.1f})")
        if buy_count == 0 and sell_count > 0:
            reason_parts.append(f"{sell_count} bearish indicators")

    return {
        "pair": pair,
        "signal": final_signal,
        "confidence": int(confidence),
        "last_price": round(last_close, 2),
        "rsi": round(rsi_last, 1) if rsi_val is not None and pd.notna(rsi_last) else None,
        "reason": ", ".join(reason_parts) or "Mixed signals",
    }


def analyze_multi(pairs_data, config=None):
    """Analyze multiple pairs. pairs_data: dict of {pair: DataFrame}"""
    results = []
    for pair, df in pairs_data.items():
        result = analyze_pair(df, pair, config)
        results.append(result)
    return results
