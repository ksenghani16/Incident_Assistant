"""Business logic for the three tools. Kept separate from the MCP layer so it is easy to test."""
import sqlite3
from datetime import datetime, timedelta, timezone

from db import iso

SEVERITIES = ("low", "medium", "high", "critical")
MAX_NOTE_LEN = 500


def list_open_incidents(conn: sqlite3.Connection, severity: str | None = None) -> list[dict]:
    """Open incidents, newest first. Optionally filter by severity."""
    if severity is not None and severity not in SEVERITIES:
        raise ValueError(f"severity must be one of {SEVERITIES}, got {severity!r}")
    sql = (
        "SELECT i.id, s.name AS service, i.title, i.severity, i.created_at "
        "FROM incidents i JOIN services s ON s.id = i.service_id "
        "WHERE i.status = 'open'"
    )
    params: list = []
    if severity:
        sql += " AND i.severity = ?"
        params.append(severity)
    sql += " ORDER BY i.created_at DESC"
    return [dict(r) for r in conn.execute(sql, params)]


def get_service_health(conn: sqlite3.Connection, service: str, hours: int = 1) -> dict:
    """Error/warn counts for one service over the last N hours, with a simple verdict."""
    if not 1 <= hours <= 72:
        raise ValueError("hours must be between 1 and 72")
    row = conn.execute("SELECT id, tier FROM services WHERE name = ?", (service,)).fetchone()
    if row is None:
        known = [r["name"] for r in conn.execute("SELECT name FROM services ORDER BY name")]
        raise ValueError(f"unknown service {service!r}; known services: {known}")
    since = iso(datetime.now(timezone.utc) - timedelta(hours=hours))
    counts = {"ERROR": 0, "WARN": 0, "INFO": 0}
    for r in conn.execute(
        "SELECT level, COUNT(*) AS n FROM logs WHERE service_id = ? AND ts >= ? GROUP BY level",
        (row["id"], since),
    ):
        counts[r["level"]] = r["n"]
    total = sum(counts.values())
    error_ratio = counts["ERROR"] / total if total else 0.0
    verdict = "down" if error_ratio >= 0.4 else "degraded" if error_ratio >= 0.15 else "healthy"
    open_incidents = conn.execute(
        "SELECT COUNT(*) FROM incidents WHERE service_id = ? AND status = 'open'", (row["id"],)
    ).fetchone()[0]
    return {
        "service": service,
        "tier": row["tier"],
        "window_hours": hours,
        "log_counts": counts,
        "error_ratio": round(error_ratio, 3),
        "verdict": verdict,
        "open_incidents": open_incidents,
    }


def add_incident_note(conn: sqlite3.Connection, incident_id: int, note: str) -> dict:
    """Append a note to an existing incident (the only write action)."""
    note = (note or "").strip()
    if not note:
        raise ValueError("note must not be empty")
    if len(note) > MAX_NOTE_LEN:
        raise ValueError(f"note too long ({len(note)} > {MAX_NOTE_LEN} chars)")
    if conn.execute("SELECT 1 FROM incidents WHERE id = ?", (incident_id,)).fetchone() is None:
        raise ValueError(f"incident {incident_id} does not exist")
    created = iso(datetime.now(timezone.utc))
    cur = conn.execute(
        "INSERT INTO incident_notes(incident_id, note, created_at) VALUES (?,?,?)",
        (incident_id, note, created),
    )
    conn.commit()
    return {"note_id": cur.lastrowid, "incident_id": incident_id, "created_at": created}
