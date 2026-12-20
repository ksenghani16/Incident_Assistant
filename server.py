"""MCP server exposing incident data to an AI agent.

Run locally over stdio:      python server.py
Run as an HTTP service:      MCP_TRANSPORT=streamable-http PORT=8080 python server.py
"""
import logging
import os
from typing import Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from starlette.requests import Request
from starlette.responses import JSONResponse

import ops
from db import connect, init_db

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("incident-assistant")

mcp = MCPServer(
    "incident-assistant",
    instructions=(
        "Tools for reading incident and service-health data (synthetic demo data) "
        "and adding notes to incidents. Read tools are safe; add_incident_note writes."
    ),
)


def _run(fn, *args):
    """Run an ops function; turn validation errors into ToolErrors so the model sees the reason."""
    with _conn() as conn:
        try:
            return fn(conn, *args)
        except ValueError as exc:
            raise ToolError(str(exc)) from exc


def _conn():
    conn = connect()
    init_db(conn)  # creates tables and seeds synthetic data on first use
    return conn


@mcp.tool()
def list_open_incidents(severity: Literal["low", "medium", "high", "critical"] | None = None) -> list[dict]:
    """List open incidents (newest first). Optionally filter by severity."""
    log.info("list_open_incidents severity=%s", severity)
    return _run(ops.list_open_incidents, severity)


@mcp.tool()
def get_service_health(service: str, hours: int = 1) -> dict:
    """Get error/warn counts and a health verdict for one service over the last N hours (1-72)."""
    log.info("get_service_health service=%s hours=%s", service, hours)
    return _run(ops.get_service_health, service, hours)


@mcp.tool()
def add_incident_note(incident_id: int, note: str) -> dict:
    """Add a short note (max 500 chars) to an existing incident. This WRITES data."""
    log.info("add_incident_note incident_id=%s len=%s", incident_id, len(note or ""))
    return _run(ops.add_incident_note, incident_id, note)


@mcp.custom_route("/health", methods=["GET"])
async def health(_: Request) -> JSONResponse:
    return JSONResponse({"status": "ok"})


if __name__ == "__main__":
    transport = os.environ.get("MCP_TRANSPORT", "stdio")
    if transport == "streamable-http":
        from mcp.server.transport_security import TransportSecuritySettings

        hosts = [h.strip() for h in os.environ.get("ALLOWED_HOSTS", "").split(",") if h.strip()]
        security = TransportSecuritySettings(
            enable_dns_rebinding_protection=bool(hosts), allowed_hosts=hosts
        )
        log.info("starting HTTP server on port %s", os.environ.get("PORT", "8080"))
        mcp.run(
            "streamable-http",
            host="0.0.0.0",
            port=int(os.environ.get("PORT", "8080")),
            transport_security=security,
        )
    else:
        mcp.run("stdio")