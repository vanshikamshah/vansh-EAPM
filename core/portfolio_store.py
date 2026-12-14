"""Paper portfolio in SQLite (Section 13): lots, cash, trades, overrides and monitoring checks.

One database file per portfolio: data/portfolio.sqlite (the investor's live paper portfolio) and
data/sim_portfolio.sqlite (the 'simulate the last N weeks' replay), so a simulation never touches
the real paper portfolio. Cash is held in INR (as in an NRE/NRO account) and shown in AED.
No real orders are ever placed — this is a ledger only.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path

import pandas as pd

from core.config import ROOT

LIVE_DB = ROOT / "data" / "portfolio.sqlite"
SIM_DB = ROOT / "data" / "sim_portfolio.sqlite"

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS lots (
    id INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT NOT NULL, buy_date TEXT NOT NULL,
    shares INTEGER NOT NULL, open_shares INTEGER NOT NULL, price_inr REAL NOT NULL,
    fx REAL NOT NULL, cost_inr REAL NOT NULL);
CREATE TABLE IF NOT EXISTS cash (
    id INTEGER PRIMARY KEY AUTOINCREMENT, date TEXT NOT NULL, amount_inr REAL NOT NULL,
    fx REAL NOT NULL, kind TEXT NOT NULL, note TEXT);
CREATE TABLE IF NOT EXISTS trades (
    id INTEGER PRIMARY KEY AUTOINCREMENT, date TEXT NOT NULL, symbol TEXT NOT NULL, side TEXT NOT NULL,
    shares INTEGER NOT NULL, price_inr REAL NOT NULL, fx REAL NOT NULL, value_inr REAL NOT NULL,
    cost_inr REAL NOT NULL, tax_inr REAL NOT NULL, gain_inr REAL NOT NULL, stcg_inr REAL NOT NULL,
    ltcg_inr REAL NOT NULL, reason TEXT, check_id INTEGER);
CREATE TABLE IF NOT EXISTS checks (
    id INTEGER PRIMARY KEY AUTOINCREMENT, run_at TEXT NOT NULL, as_of TEXT NOT NULL, kind TEXT NOT NULL,
    decision TEXT NOT NULL, status TEXT NOT NULL, value_aed REAL, report TEXT);
CREATE TABLE IF NOT EXISTS overrides (
    id INTEGER PRIMARY KEY AUTOINCREMENT, time TEXT NOT NULL, action TEXT NOT NULL, symbol TEXT,
    detail TEXT, reason TEXT, theme_ok INTEGER);
"""


class Store:
    def __init__(self, path: Path = LIVE_DB):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as c:
            c.executescript(SCHEMA)

    @contextmanager
    def _conn(self):
        con = sqlite3.connect(self.path)
        con.row_factory = sqlite3.Row
        try:
            yield con
            con.commit()
        finally:
            con.close()

    # ── meta (portfolio settings) ────────────────────────────────────────────
    def set_meta(self, **kv) -> None:
        with self._conn() as c:
            for k, v in kv.items():
                c.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (k, json.dumps(v, default=str)))

    def meta(self) -> dict:
        with self._conn() as c:
            return {r["key"]: json.loads(r["value"]) for r in c.execute("SELECT * FROM meta")}

    def exists(self) -> bool:
        return "created" in self.meta()

    def reset(self) -> None:
        with self._conn() as c:
            for t in ("meta", "lots", "cash", "trades", "checks"):
                c.execute(f"DELETE FROM {t}")

    # ── cash ─────────────────────────────────────────────────────────────────
    def add_cash(self, d: date, amount_inr: float, fx: float, kind: str, note: str = "") -> None:
        with self._conn() as c:
            c.execute("INSERT INTO cash (date, amount_inr, fx, kind, note) VALUES (?,?,?,?,?)",
                      (str(d), float(amount_inr), float(fx), kind, note))

    def cash_inr(self) -> float:
        with self._conn() as c:
            return float(c.execute("SELECT COALESCE(SUM(amount_inr),0) FROM cash").fetchone()[0])

    def cash_ledger(self) -> pd.DataFrame:
        with self._conn() as c:
            return pd.read_sql("SELECT * FROM cash ORDER BY id", c)

    def contributions_aed(self) -> float:
        """AED the investor put in (deposits), at the AED amount they sent."""
        with self._conn() as c:
            row = c.execute("SELECT COALESCE(SUM(amount_inr / fx),0) FROM cash WHERE kind='deposit_gross'").fetchone()
        return float(row[0])

    # ── lots & trades ────────────────────────────────────────────────────────
    def add_lot(self, symbol: str, d: date, shares: int, price_inr: float, fx: float, cost_inr: float) -> None:
        with self._conn() as c:
            c.execute("INSERT INTO lots (symbol, buy_date, shares, open_shares, price_inr, fx, cost_inr) "
                      "VALUES (?,?,?,?,?,?,?)", (symbol, str(d), int(shares), int(shares), float(price_inr),
                                                 float(fx), float(cost_inr)))

    def lots(self, open_only: bool = True) -> pd.DataFrame:
        q = "SELECT * FROM lots" + (" WHERE open_shares > 0" if open_only else "") + " ORDER BY buy_date, id"
        with self._conn() as c:
            df = pd.read_sql(q, c)
        df["buy_date"] = pd.to_datetime(df["buy_date"])
        return df

    def reduce_lot(self, lot_id: int, qty: int) -> None:
        with self._conn() as c:
            c.execute("UPDATE lots SET open_shares = open_shares - ? WHERE id = ?", (int(qty), int(lot_id)))

    def positions(self) -> pd.Series:
        lots = self.lots()
        return lots.groupby("symbol")["open_shares"].sum().astype(int) if len(lots) else pd.Series(dtype=int)

    def add_trade(self, **t) -> None:
        cols = ["date", "symbol", "side", "shares", "price_inr", "fx", "value_inr", "cost_inr", "tax_inr", "gain_inr",
                "stcg_inr", "ltcg_inr", "reason", "check_id"]
        with self._conn() as c:
            c.execute(f"INSERT INTO trades ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                      [str(t.get(k)) if k == "date" else t.get(k) for k in cols])

    def trades(self) -> pd.DataFrame:
        with self._conn() as c:
            return pd.read_sql("SELECT * FROM trades ORDER BY id", c)

    # ── checks ───────────────────────────────────────────────────────────────
    def add_check(self, as_of: date, kind: str, decision: str, status: str, value_aed: float, report: dict) -> int:
        with self._conn() as c:
            cur = c.execute("INSERT INTO checks (run_at, as_of, kind, decision, status, value_aed, report) "
                            "VALUES (?,?,?,?,?,?,?)", (datetime.now().isoformat(timespec="seconds"), str(as_of), kind,
                                                       decision, status, value_aed, json.dumps(report, default=str)))
            return int(cur.lastrowid)

    def set_check_status(self, check_id: int, status: str) -> None:
        with self._conn() as c:
            c.execute("UPDATE checks SET status = ? WHERE id = ?", (status, int(check_id)))

    def checks(self) -> pd.DataFrame:
        with self._conn() as c:
            return pd.read_sql("SELECT * FROM checks ORDER BY id", c)

    def check(self, check_id: int) -> dict | None:
        with self._conn() as c:
            r = c.execute("SELECT * FROM checks WHERE id = ?", (int(check_id),)).fetchone()
        if not r:
            return None
        d = dict(r)
        d["report"] = json.loads(d["report"])
        return d

    def last_check(self) -> dict | None:
        ch = self.checks()
        return self.check(int(ch["id"].iloc[-1])) if len(ch) else None

    # ── overrides ────────────────────────────────────────────────────────────
    def log_override(self, action: str, symbol: str, detail: str, reason: str = "", theme_ok: bool = True) -> None:
        with self._conn() as c:
            c.execute("INSERT INTO overrides (time, action, symbol, detail, reason, theme_ok) VALUES (?,?,?,?,?,?)",
                      (datetime.now().isoformat(timespec="seconds"), action, symbol, detail, reason, int(theme_ok)))

    def overrides(self) -> pd.DataFrame:
        with self._conn() as c:
            return pd.read_sql("SELECT * FROM overrides ORDER BY id", c)
