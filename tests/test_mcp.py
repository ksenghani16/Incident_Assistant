"""End-to-end: call the real MCP tools through an in-memory MCP client."""
import asyncio

import pytest

import db
import server
from mcp.client.client import Client


@pytest.fixture(autouse=True)
def temp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "test.db"))


def call(name, args=None):
    async def go():
        async with Client(server.mcp) as client:
            return await client.call_tool(name, args or {})

    return asyncio.run(go())


def test_tools_are_registered():
    async def go():
        async with Client(server.mcp) as client:
            return {t.name for t in (await client.list_tools()).tools}

    assert asyncio.run(go()) == {"list_open_incidents", "get_service_health", "add_incident_note"}


def test_list_open_incidents_via_mcp():
    result = call("list_open_incidents", {"severity": "critical"})
    assert not result.is_error


def test_service_health_via_mcp():
    result = call("get_service_health", {"service": "auth-service", "hours": 24})
    assert not result.is_error
    assert "verdict" in str(result.structured_content or result.content)


def test_bad_input_is_reported_as_error():
    assert call("get_service_health", {"service": "nope"}).is_error
    assert call("list_open_incidents", {"severity": "urgent"}).is_error
    assert call("add_incident_note", {"incident_id": 9999, "note": "hi"}).is_error


def test_validation_errors_show_the_real_reason():
    result = call("get_service_health", {"service": "fake-service"})
    assert result.is_error
    assert "unknown service" in result.content[0].text