# Incident Assistant (MCP server + AI agent)

A small project that shows an AI agent using **MCP (Model Context Protocol)** tools to answer
questions about services and incidents.

> All data is **synthetic** (randomly generated demo data). No real services or customers.

```
 you ──question──▶ agent.py (LLM + tool-use loop)
                       │  MCP (stdio locally, HTTP when deployed)
                       ▼
                  server.py (MCP server)  ──▶ ops.py ──▶ SQLite
                  tools: list_open_incidents, get_service_health, add_incident_note
```

## Tools

| Tool | Type | What it does |
|------|------|--------------|
| `list_open_incidents(severity?)` | read | Open incidents, newest first, optional severity filter |
| `get_service_health(service, hours=1)` | read | Error/warn counts + `healthy`/`degraded`/`down` verdict |
| `add_incident_note(incident_id, note)` | **write** | Adds a note (max 500 chars) to an existing incident |

Inputs are validated (bad severity, unknown service, empty/oversized notes, unknown incident ids
all return clear errors), and every call is logged.

## Run locally (free - no paid API needed)

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt

pytest -q                          # 22 tests, no model or API key needed
```

The agent works with any OpenAI-compatible API. Pick one:

**Option A - Ollama (free, runs on your computer)**

```bash
# 1. install Ollama from https://ollama.com and make sure it is running
# 2. download a model that supports tool calling (about 5 GB)
ollama pull llama3.1:8b
# 3. ask questions (these are the defaults, no env vars needed)
python agent.py "Which critical incidents are open right now?"
python agent.py "How is payments-api doing over the last 24 hours?"
python agent.py "Add a note to incident 4: restarted the pod, watching latency"
```

Low on RAM? Try a smaller tool-capable model, e.g. `ollama pull llama3.2:3b`, then
`export LLM_MODEL=llama3.2:3b`. Small models call tools less reliably - if answers look wrong,
use a larger model. Models with tool support are listed at https://ollama.com/search?c=tools

**Option B - Groq (free tier, hosted)**

```bash
export LLM_BASE_URL=https://api.groq.com/openai/v1
export LLM_API_KEY=your-groq-key
export LLM_MODEL=<a tool-capable model from console.groq.com>
python agent.py "Which critical incidents are open right now?"
```

(Windows PowerShell: `$env:LLM_MODEL="llama3.1:8b"` instead of `export`.)

`agent.py` starts `server.py` itself over stdio, so you do not need to run the server separately.

## Run the server as an HTTP service

```bash
MCP_TRANSPORT=streamable-http PORT=8080 python server.py
curl localhost:8080/health                      # {"status":"ok"}
MCP_SERVER_URL=http://localhost:8080/mcp python agent.py "List open high severity incidents"
```

## Docker

```bash
docker build -t incident-assistant .
docker run -p 8080:8080 incident-assistant
curl localhost:8080/health
```


## Design notes

- `ops.py` holds the logic and `server.py` is a thin MCP wrapper, so logic is unit-tested without MCP.
- The seed data is deterministic (fixed random seed) and `payments-api` / `auth-service` are
  deliberately noisier, so health verdicts differ between services.
- SQLite lives in the container's `/tmp`, so data resets whenever Cloud Run starts a new instance.
  That is fine for a demo; a real deployment would use Cloud SQL.
- Over HTTP, DNS-rebinding protection is off unless you set `ALLOWED_HOSTS` (comma-separated
  hostnames, e.g. your `*.run.app` host).

## Ideas to extend

- Add a `resolve_incident` tool behind a confirmation step (human-in-the-loop).
- Add authentication to the HTTP endpoint.
- Log tool calls to Cloud Logging and add a latency metric.
- Evaluate the agent: a list of questions with expected tool calls, scored automatically.
