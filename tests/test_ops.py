import pytest

import ops
from db import connect, init_db


@pytest.fixture
def conn():
    c = connect(":memory:")
    init_db(c)
    yield c
    c.close()


def test_seed_is_idempotent(conn):
    before = conn.execute("SELECT COUNT(*) FROM services").fetchone()[0]
    init_db(conn)
    assert conn.execute("SELECT COUNT(*) FROM services").fetchone()[0] == before == 5


def test_list_open_incidents_only_open(conn):
    rows = ops.list_open_incidents(conn)
    assert len(rows) == 8
    ids = {r["id"] for r in rows}
    resolved = {r["id"] for r in conn.execute("SELECT id FROM incidents WHERE status='resolved'")}
    assert not ids & resolved


def test_list_open_incidents_severity_filter(conn):
    for sev in ops.SEVERITIES:
        assert all(r["severity"] == sev for r in ops.list_open_incidents(conn, sev))


def test_list_open_incidents_bad_severity(conn):
    with pytest.raises(ValueError, match="severity"):
        ops.list_open_incidents(conn, "urgent")


def test_service_health_shape_and_verdict(conn):
    h = ops.get_service_health(conn, "payments-api", hours=24)
    assert h["verdict"] in {"healthy", "degraded", "down"}
    assert h["log_counts"]["ERROR"] > 0
    assert 0 <= h["error_ratio"] <= 1


def test_service_health_noisy_vs_quiet(conn):
    noisy = ops.get_service_health(conn, "payments-api", hours=24)["error_ratio"]
    quiet = ops.get_service_health(conn, "reporting-batch", hours=24)["error_ratio"]
    assert noisy > quiet


def test_service_health_unknown_service(conn):
    with pytest.raises(ValueError, match="unknown service"):
        ops.get_service_health(conn, "nope")


@pytest.mark.parametrize("hours", [0, -1, 73])
def test_service_health_bad_hours(conn, hours):
    with pytest.raises(ValueError, match="hours"):
        ops.get_service_health(conn, "payments-api", hours=hours)


def test_add_note_roundtrip(conn):
    out = ops.add_incident_note(conn, 1, "  restarted the pod  ")
    row = conn.execute("SELECT note FROM incident_notes WHERE id = ?", (out["note_id"],)).fetchone()
    assert row["note"] == "restarted the pod"


@pytest.mark.parametrize("note", ["", "   ", "x" * 501])
def test_add_note_rejects_bad_notes(conn, note):
    with pytest.raises(ValueError):
        ops.add_incident_note(conn, 1, note)


def test_add_note_unknown_incident(conn):
    with pytest.raises(ValueError, match="does not exist"):
        ops.add_incident_note(conn, 9999, "hello")
    assert conn.execute("SELECT COUNT(*) FROM incident_notes").fetchone()[0] == 0
