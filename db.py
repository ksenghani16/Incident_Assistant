"""SQLite setup and synthetic seed data for the incident assistant.

All data here is SYNTHETIC (randomly generated) - there are no real services.
"""
import os
import random
import sqlite3
from datetime import datetime, timedelta, timezone

DB_PATH = os.environ.get("INCIDENT_DB", "incidents.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS services (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    owner TEXT NOT NULL,
    tier INTEGER NOT NULL            -- 1 = most critical
);
CREATE TABLE IF NOT EXISTS incidents (
    id INTEGER PRIMARY KEY,
    service_id INTEGER NOT NULL REFERENCES services(id),
    title TEXT NOT NULL,
    severity TEXT NOT NULL CHECK (severity IN ('low','medium','high','critical')),
    status TEXT NOT NULL CHECK (status IN ('open','resolved')),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS incident_notes (
    id INTEGER PRIMARY KEY,
    incident_id INTEGER NOT NULL REFERENCES incidents(id),
    note TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS logs (
    id INTEGER PRIMARY KEY,
    service_id INTEGER NOT NULL REFERENCES services(id),
    level TEXT NOT NULL CHECK (level IN ('INFO','WARN','ERROR')),
    message TEXT NOT NULL,
    ts TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_logs_service_ts ON logs(service_id, ts);
CREATE INDEX IF NOT EXISTS idx_incidents_status ON incidents(status, severity);
"""

SERVICES = [
    ("payments-api", "team-payments", 1),
    ("auth-service", "team-identity", 1),
    ("notification-worker", "team-messaging", 2),
    ("reporting-batch", "team-data", 3),
    ("search-gateway", "team-platform", 2),
]

INCIDENT_TITLES = [
    "Elevated 5xx error rate",
    "High p99 latency",
    "Database connection pool exhausted",
    "Queue backlog growing",
    "Certificate expiring soon",
    "Memory usage above 90%",
]

ERROR_MESSAGES = [
    "upstream timeout after 30s",
    "connection refused by db-primary",
    "unhandled exception in request handler",
    "retry limit exceeded",
]


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def connect(path: str | None = None) -> sqlite3.Connection:
    conn = sqlite3.connect(path or DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(conn: sqlite3.Connection, seed: bool = True, rng_seed: int = 42) -> None:
    """Create tables and (optionally) fill them with synthetic data once."""
    conn.executescript(SCHEMA)
    if not seed or conn.execute("SELECT COUNT(*) FROM services").fetchone()[0]:
        return
    rng = random.Random(rng_seed)
    now = datetime.now(timezone.utc)
    for name, owner, tier in SERVICES:
        conn.execute("INSERT INTO services(name, owner, tier) VALUES (?,?,?)", (name, owner, tier))
    service_ids = [r["id"] for r in conn.execute("SELECT id FROM services")]

    # logs over the last 24h; payments-api and auth-service get extra errors
    for sid in service_ids:
        error_rate = 0.35 if sid in (1, 2) else 0.05
        for _ in range(120):
            ts = now - timedelta(minutes=rng.randint(0, 24 * 60))
            r = rng.random()
            level = "ERROR" if r < error_rate else ("WARN" if r < error_rate + 0.15 else "INFO")
            msg = rng.choice(ERROR_MESSAGES) if level == "ERROR" else "request handled"
            conn.execute(
                "INSERT INTO logs(service_id, level, message, ts) VALUES (?,?,?,?)",
                (sid, level, msg, iso(ts)),
            )

    severities = ["low", "medium", "high", "critical"]
    for i in range(12):
        sid = rng.choice(service_ids)
        created = now - timedelta(hours=rng.randint(1, 72))
        status = "open" if i < 8 else "resolved"
        conn.execute(
            "INSERT INTO incidents(service_id, title, severity, status, created_at) VALUES (?,?,?,?,?)",
            (sid, rng.choice(INCIDENT_TITLES), rng.choice(severities), status, iso(created)),
        )
    conn.commit()
