from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator


SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS slots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK(capacity >= 0),
    available INTEGER NOT NULL CHECK(available >= 0),
    created_at REAL NOT NULL,
    CHECK(available <= capacity)
);

CREATE TABLE IF NOT EXISTS holds (
    id TEXT PRIMARY KEY,
    slot_id INTEGER NOT NULL REFERENCES slots(id),
    user_id TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('active','confirmed','expired','cancelled')),
    expires_at REAL NOT NULL,
    idempotency_key TEXT UNIQUE,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS reservations (
    id TEXT PRIMARY KEY,
    hold_id TEXT NOT NULL UNIQUE REFERENCES holds(id),
    slot_id INTEGER NOT NULL REFERENCES slots(id),
    user_id TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('confirmed','cancelled')),
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_holds_slot_status
ON holds(slot_id, status);

CREATE INDEX IF NOT EXISTS idx_holds_expiry
ON holds(status, expires_at);
"""


class Database:
    def __init__(self, path: str | Path):
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.initialize()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(
            self.path,
            timeout=30,
            isolation_level=None,
            check_same_thread=False,
        )
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=30000")
        try:
            yield conn
        finally:
            conn.close()

    def initialize(self):
        with self.connect() as conn:
            conn.executescript(SCHEMA)
