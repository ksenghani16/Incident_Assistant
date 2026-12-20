"""A small agent: an LLM decides which MCP tools to call, this script runs them.

Works with ANY OpenAI-compatible chat API, so no paid account is needed:

  Ollama (free, local):   default - just run `ollama serve` and pull a model that supports tools
  Groq (free tier):       export LLM_BASE_URL=https://api.groq.com/openai/v1
                          export LLM_API_KEY=<your groq key>
                          export LLM_MODEL=<a tool-capable Groq model, see console.groq.com>

Usage:
    python agent.py "Which critical incidents are open right now?"
    MCP_SERVER_URL=https://<your-cloud-run-url>/mcp python agent.py "How is payments-api doing?"

Without MCP_SERVER_URL it starts server.py itself over stdio.
"""
import asyncio
import json
import os
import sys
from pathlib import Path

from mcp import StdioServerParameters
from mcp.client.client import Client
from openai import AsyncOpenAI

BASE_URL = os.environ.get("LLM_BASE_URL", "http://localhost:11434/v1")  # Ollama default
API_KEY = os.environ.get("LLM_API_KEY", "ollama")  # Ollama ignores the key but the SDK needs one
MODEL = os.environ.get("LLM_MODEL", "llama3.1:8b")

SYSTEM = (
    "You are an on-call assistant. Use the tools to answer questions about incidents and "
    "service health. Only state facts the tools returned. Only call add_incident_note if "
    "the user explicitly asks you to write a note. The data is synthetic demo data."
)


def to_openai_tools(mcp_tools) -> list[dict]:
    """Convert MCP tool definitions to the OpenAI-style function format."""
    return [
        {
            "type": "function",
            "function": {
                "name": t.name,
                "description": t.description or "",
                "parameters": t.input_schema,
            },
        }
        for t in mcp_tools
    ]


def result_text(result) -> str:
    """Flatten an MCP tool result into text the model can read."""
    parts = [getattr(b, "text", "") for b in result.content]
    text = "\n".join(p for p in parts if p) or json.dumps(result.structured_content)
    return f"ERROR: {text}" if result.is_error else text


def clean_args(args: dict) -> dict:
    """Small local models often send "null" or "" for optional arguments. Drop those."""
    return {k: v for k, v in args.items() if v is not None and str(v).strip().lower() not in ("", "null", "none")}


async def run_agent(question: str, client, llm, max_steps: int = 6) -> str:
    """Tool-use loop: ask the model, run any tools it requests, feed results back."""
    tools = to_openai_tools((await client.list_tools()).tools)
    messages = [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": question},
    ]
    for _ in range(max_steps):
        response = await llm.chat.completions.create(
            model=MODEL, messages=messages, tools=tools, temperature=0
        )
        msg = response.choices[0].message
        if not msg.tool_calls:
            return msg.content or ""
        messages.append(msg.model_dump(exclude_none=True))
        for call in msg.tool_calls:
            try:
                args = json.loads(call.function.arguments or "{}")
            except json.JSONDecodeError:
                content = "ERROR: tool arguments were not valid JSON"
            else:
                args = clean_args(args)
                print(f"  -> tool call: {call.function.name}({json.dumps(args)})", file=sys.stderr)
                content = result_text(await client.call_tool(call.function.name, args))
                if content.startswith("ERROR"):
                    print(f"  !! tool error: {content}", file=sys.stderr)
            messages.append({"role": "tool", "tool_call_id": call.id, "content": content})
    return "Stopped: too many tool-call steps."


async def main(question: str) -> None:
    url = os.environ.get("MCP_SERVER_URL")
    server = url or StdioServerParameters(
        command=sys.executable, args=[str(Path(__file__).with_name("server.py"))]
    )
    llm = AsyncOpenAI(base_url=BASE_URL, api_key=API_KEY)
    async with Client(server) as client:
        print(await run_agent(question, client, llm))


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit('usage: python agent.py "your question"')
    asyncio.run(main(" ".join(sys.argv[1:])))