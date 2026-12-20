"""Test the agent loop without a real model: once with a fake, once through the real OpenAI SDK
against a mocked HTTP transport (so the SDK's response parsing is exercised too)."""
import asyncio
import json
from types import SimpleNamespace as NS

import httpx
import pytest
from openai import AsyncOpenAI

import agent
import db
import server
from mcp.client.client import Client


@pytest.fixture(autouse=True)
def temp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "test.db"))


def completion(message: dict) -> dict:
    return {
        "id": "c1", "object": "chat.completion", "created": 0, "model": "fake",
        "choices": [{"index": 0, "finish_reason": "stop", "message": message}],
    }


def make_llm(handler) -> AsyncOpenAI:
    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return AsyncOpenAI(base_url="http://fake/v1", api_key="x", http_client=http)


def test_agent_runs_tool_and_returns_answer():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen.append(body)
        if len(seen) == 1:
            return httpx.Response(200, json=completion({
                "role": "assistant", "content": None,
                "tool_calls": [{"id": "t1", "type": "function", "function": {
                    "name": "list_open_incidents", "arguments": json.dumps({"severity": "high"})}}],
            }))
        return httpx.Response(200, json=completion({"role": "assistant", "content": "done"}))

    async def go():
        async with Client(server.mcp) as client:
            return await agent.run_agent("any high incidents?", client, make_llm(handler))

    assert asyncio.run(go()) == "done"
    # the second request must carry the tool result back to the model
    tool_msg = seen[1]["messages"][-1]
    assert tool_msg["role"] == "tool" and tool_msg["tool_call_id"] == "t1"
    assert not tool_msg["content"].startswith("ERROR")
    assert "tools" in seen[0] and seen[0]["tools"][0]["type"] == "function"


def test_bad_tool_arguments_are_reported_not_crashed():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(json.loads(request.content))
        if len(calls) == 1:
            return httpx.Response(200, json=completion({
                "role": "assistant", "content": None,
                "tool_calls": [{"id": "t1", "type": "function", "function": {
                    "name": "get_service_health", "arguments": "{not json"}}],
            }))
        return httpx.Response(200, json=completion({"role": "assistant", "content": "ok"}))

    async def go():
        async with Client(server.mcp) as client:
            return await agent.run_agent("health?", client, make_llm(handler))

    assert asyncio.run(go()) == "ok"
    assert calls[1]["messages"][-1]["content"].startswith("ERROR")


def test_tools_convert_to_openai_format():
    async def go():
        async with Client(server.mcp) as client:
            return agent.to_openai_tools((await client.list_tools()).tools)

    tools = asyncio.run(go())
    assert {t["function"]["name"] for t in tools} == {
        "list_open_incidents", "get_service_health", "add_incident_note"}
    assert all(t["function"]["parameters"]["type"] == "object" for t in tools)


def test_clean_args_drops_null_like_values():
    assert agent.clean_args({"severity": "null", "hours": "24", "x": "", "y": None}) == {"hours": "24"}


def test_null_severity_from_model_is_ignored_and_errors_are_shown(capsys):
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        if len(seen) == 1:
            return httpx.Response(200, json=completion({
                "role": "assistant", "content": None,
                "tool_calls": [
                    {"id": "t1", "type": "function", "function": {
                        "name": "list_open_incidents", "arguments": json.dumps({"severity": "null"})}},
                    {"id": "t2", "type": "function", "function": {
                        "name": "get_service_health", "arguments": json.dumps({"service": "fake-service"})}},
                ],
            }))
        return httpx.Response(200, json=completion({"role": "assistant", "content": "ok"}))

    async def go():
        async with Client(server.mcp) as client:
            return await agent.run_agent("q", client, make_llm(handler))

    assert asyncio.run(go()) == "ok"
    tool_msgs = [m for m in seen[1]["messages"] if m["role"] == "tool"]
    assert not tool_msgs[0]["content"].startswith("ERROR")   # "null" severity no longer fails
    assert tool_msgs[1]["content"].startswith("ERROR")       # unknown service still errors
    assert "tool error" in capsys.readouterr().err           # and the error is printed