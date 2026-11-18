"""SQLite state plus an append-only, hash-chained decision ledger.

Each ledger entry commits to the previous one, so editing or deleting a past
decision after seeing the outcome breaks `verify()`.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

GENESIS = "0" * 64

SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS ledger(seq INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL,
  kind TEXT NOT NULL, ref TEXT, payload TEXT NOT NULL, prev_hash TEXT NOT NULL, hash TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ledger_kind ON ledger(kind, seq);
CREATE TRIGGER IF NOT EXISTS ledger_no_update BEFORE UPDATE ON ledger BEGIN SELECT RAISE(ABORT,'ledger is append-only'); END;
CREATE TRIGGER IF NOT EXISTS ledger_no_delete BEFORE DELETE ON ledger BEGIN SELECT RAISE(ABORT,'ledger is append-only'); END;
CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS evidence(id TEXT PRIMARY KEY, source TEXT, tier INT, title TEXT, url TEXT,
  tickers TEXT, ecosystems TEXT, published_at TEXT, captured_at TEXT, polarity REAL, materiality REAL,
  suspect INT DEFAULT 0, price_at_capture TEXT DEFAULT '{}', annotated_by TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS orders(client_ref TEXT PRIMARY KEY, broker_id TEXT, symbol TEXT, side TEXT, qty INT,
  limit_price REAL, purpose TEXT, thesis_id TEXT, stop REAL, status TEXT, filled_qty INT DEFAULT 0,
  avg_fill REAL DEFAULT 0, created_at TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS positions(symbol TEXT PRIMARY KEY, entry REAL, stop REAL, initial_stop REAL,
  thesis_id TEXT, opened_at TEXT, sessions_held INT DEFAULT 0, last_session TEXT DEFAULT '', harvested INT DEFAULT 0);
CREATE TABLE IF NOT EXISTS trades(id INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT, ecosystem TEXT, qty INT, entry REAL,
  exit REAL, pnl REAL, r REAL, reason TEXT, thesis_id TEXT, opened_at TEXT, closed_at TEXT, error_class TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS nav(ts TEXT, book TEXT, nav REAL, PRIMARY KEY(ts, book));
CREATE TABLE IF NOT EXISTS theses(id TEXT PRIMARY KEY, symbol TEXT, created_at TEXT, role TEXT, body TEXT);
CREATE TABLE IF NOT EXISTS reviews(id INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT, session TEXT, role TEXT,
  stance TEXT, confidence REAL, summary TEXT, evidence_ids TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS cio_decisions(symbol TEXT, session TEXT, label TEXT, adjustment REAL, rationale TEXT,
  rebuttal TEXT, invalidation TEXT, created_at TEXT, PRIMARY KEY(symbol, session));
CREATE TABLE IF NOT EXISTS shadow(id INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT, kind TEXT, reason TEXT, ref_price REAL,
  created_at TEXT, session TEXT, ret_1 REAL, ret_3 REAL, ret_5 REAL, bench_ref REAL);
CREATE TABLE IF NOT EXISTS shadow_books(book TEXT, symbol TEXT, qty REAL, entry REAL, PRIMARY KEY(book, symbol));
CREATE TABLE IF NOT EXISTS shadow_cash(book TEXT PRIMARY KEY, cash REAL);
CREATE TABLE IF NOT EXISTS credits(session_id TEXT PRIMARY KEY, agent TEXT, credits REAL, ts TEXT);
"""


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def canonical(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)


class Store:
    def __init__(self, path: str | Path):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path, check_same_thread=False, timeout=30, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        self.db.executescript(SCHEMA)

    def x(self, sql: str, args: Iterable = ()) -> sqlite3.Cursor:
        with self.lock:
            return self.db.execute(sql, tuple(args))

    def rows(self, sql: str, args: Iterable = ()) -> list[dict]:
        return [dict(r) for r in self.x(sql, args).fetchall()]

    def one(self, sql: str, args: Iterable = ()) -> dict | None:
        row = self.x(sql, args).fetchone()
        return dict(row) if row else None

    def get(self, key: str, default: Any = None) -> Any:
        row = self.one("SELECT v FROM kv WHERE k=?", (key,))
        return json.loads(row["v"]) if row else default

    def set(self, key: str, value: Any) -> None:
        self.x("INSERT INTO kv VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (key, json.dumps(value, default=str)))

    def append(self, kind: str, payload: dict, ref: str = "", ts: str | None = None) -> str:
        with self.lock:
            ts = ts or utcnow()
            last = self.one("SELECT hash FROM ledger ORDER BY seq DESC LIMIT 1")
            prev = last["hash"] if last else GENESIS
            body = canonical(payload)
            digest = hashlib.sha256(f"{prev}|{ts}|{kind}|{ref}|{body}".encode()).hexdigest()
            self.x("INSERT INTO ledger(ts,kind,ref,payload,prev_hash,hash) VALUES(?,?,?,?,?,?)", (ts, kind, ref, body, prev, digest))
            return digest

    def verify(self) -> dict:
        prev, count = GENESIS, 0
        for row in self.x("SELECT * FROM ledger ORDER BY seq"):
            expected = hashlib.sha256(f"{prev}|{row['ts']}|{row['kind']}|{row['ref']}|{row['payload']}".encode()).hexdigest()
            if row["prev_hash"] != prev or row["hash"] != expected:
                return {"ok": False, "broken_at": row["seq"], "entries": count}
            prev, count = row["hash"], count + 1
        return {"ok": True, "entries": count, "head": prev}

    def ledger(self, kind: str | None = None, limit: int = 200) -> list[dict]:
        sql = "SELECT * FROM ledger" + (" WHERE kind=?" if kind else "") + " ORDER BY seq DESC LIMIT ?"
        rows = self.rows(sql, (kind, limit) if kind else (limit,))
        for row in rows:
            row["payload"] = json.loads(row["payload"])
        return rows
