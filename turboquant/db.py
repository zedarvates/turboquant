"""TurboQuant — Database layer (SQLite WAL)"""
import sqlite3, os, time
from datetime import datetime, timezone
from pathlib import Path

DB_DIR = Path(os.environ.get("HERMES_HOME", "~/.hermes")).expanduser() / "data" / "turboquant"
DB_PATH = DB_DIR / "trades.db"


def _ensure_dir():
    DB_DIR.mkdir(parents=True, exist_ok=True)


def _conn():
    _ensure_dir()
    c = sqlite3.connect(str(DB_PATH))
    c.execute("PRAGMA journal_mode=WAL")
    c.execute("PRAGMA foreign_keys=ON")
    return c


def init_db():
    _ensure_dir()
    with _conn() as c:
        c.executescript("""
            CREATE TABLE IF NOT EXISTS signals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                pair TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                indicator TEXT,
                value REAL,
                signal TEXT NOT NULL CHECK(signal IN('buy','sell','hold')),
                confidence REAL
            );
            CREATE INDEX IF NOT EXISTS idx_signals_pair_ts ON signals(pair, timestamp);

            CREATE TABLE IF NOT EXISTS trades (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                pair TEXT NOT NULL,
                side TEXT NOT NULL CHECK(side IN('buy','sell')),
                entry_price REAL,
                exit_price REAL,
                quantity REAL NOT NULL,
                entry_time TEXT NOT NULL,
                exit_time TEXT,
                pnl REAL,
                status TEXT DEFAULT 'open' CHECK(status IN('open','closed'))
            );
            CREATE INDEX IF NOT EXISTS idx_trades_pair_time ON trades(pair, entry_time);

            CREATE TABLE IF NOT EXISTS positions (
                pair TEXT PRIMARY KEY,
                side TEXT,
                entry_price REAL,
                quantity REAL,
                current_price REAL,
                unrealized_pnl REAL
            );
        """)


def log_signal(pair, indicator, value, signal, confidence):
    with _conn() as c:
        cur = c.execute(
            "INSERT INTO signals(pair, timestamp, indicator, value, signal, confidence) VALUES(?,?,?,?,?,?)",
            [pair, datetime.now(timezone.utc).isoformat(), indicator, value, signal, confidence],
        )
        return cur.lastrowid


def open_trade(pair, side, price, quantity):
    with _conn() as c:
        now = datetime.now(timezone.utc).isoformat()
        cur = c.execute(
            "INSERT INTO trades(pair, side, entry_price, quantity, entry_time, status) VALUES(?,?,?,?,?,'open')",
            [pair, side, price, quantity, now],
        )
        trade_id = cur.lastrowid
        # Upsert position
        c.execute(
            "INSERT INTO positions(pair, side, entry_price, quantity, current_price, unrealized_pnl) VALUES(?,?,?,?,?,0) "
            "ON CONFLICT(pair) DO UPDATE SET side=excluded.side, entry_price=excluded.entry_price, "
            "quantity=excluded.quantity, current_price=excluded.current_price",
            [pair, side, price, quantity, price],
        )
        return trade_id


def close_trade(trade_id, exit_price):
    with _conn() as c:
        row = c.execute("SELECT pair, side, entry_price, quantity FROM trades WHERE id=? AND status='open'",
                        [trade_id]).fetchone()
        if not row:
            return None
        pair, side, entry, qty = row
        pnl = (exit_price - entry) * qty if side == 'buy' else (entry - exit_price) * qty
        now = datetime.now(timezone.utc).isoformat()
        c.execute("UPDATE trades SET exit_price=?, exit_time=?, pnl=?, status='closed' WHERE id=?",
                  [exit_price, now, pnl, trade_id])
        c.execute("DELETE FROM positions WHERE pair=?", [pair])
        return pnl


def update_position(pair, current_price):
    with _conn() as c:
        pos = c.execute("SELECT pair, side, entry_price, quantity FROM positions WHERE pair=?",
                        [pair]).fetchone()
        if not pos:
            return None
        _, side, entry, qty = pos
        upnl = (current_price - entry) * qty if side == 'buy' else (entry - current_price) * qty
        c.execute("UPDATE positions SET current_price=?, unrealized_pnl=? WHERE pair=?",
                  [current_price, upnl, pair])
        return {"pair": pair, "unrealized_pnl": round(upnl, 2)}


def get_positions():
    with _conn() as c:
        rows = c.execute("SELECT pair, side, entry_price, quantity, current_price, unrealized_pnl FROM positions").fetchall()
        return [{"pair": r[0], "side": r[1], "entry_price": r[2], "quantity": r[3],
                 "current_price": r[4], "unrealized_pnl": r[5]} for r in rows]


def get_trade_history(limit=50):
    with _conn() as c:
        rows = c.execute(
            "SELECT id, pair, side, entry_price, exit_price, quantity, entry_time, exit_time, pnl, status "
            "FROM trades ORDER BY entry_time DESC LIMIT ?", [limit]
        ).fetchall()
        return [{"id": r[0], "pair": r[1], "side": r[2], "entry_price": r[3], "exit_price": r[4],
                 "quantity": r[5], "entry_time": r[6], "exit_time": r[7], "pnl": r[8], "status": r[9]}
                for r in rows]


def get_performance():
    with _conn() as c:
        total = c.execute("SELECT COUNT(*), COALESCE(SUM(pnl),0) FROM trades WHERE status='closed'").fetchone()
        wins = c.execute("SELECT COUNT(*) FROM trades WHERE status='closed' AND pnl>0").fetchone()[0]
        closed = total[0] or 0
        return {
            "total_trades": closed,
            "winning_trades": wins,
            "win_rate": round(wins / closed * 100, 1) if closed else 0,
            "total_pnl": round(total[1] or 0, 2),
        }
