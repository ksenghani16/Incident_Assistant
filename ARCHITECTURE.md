# Incident Assistant: how it works

An MCP server gives an AI agent three safe tools over a SQLite database of **synthetic** incidents and logs. The model decides which tool to call; the server checks the inputs and runs it. The model never touches the database.

## 1. System overview

```mermaid
flowchart TB
    U([User]) -->|"python agent.py 'question'"| A

    subgraph Agent["agent.py: the agent"]
        A[Tool-calling loop, max 6 steps]
        C[clean_args: drops 'null' and empty values]
        A --> C
    end

    L[["LLM: Ollama llama3.1:8b"]]
    A <-->|"OpenAI-compatible API, localhost:11434/v1"| L

    C <-->|"MCP over stdio or HTTP /mcp"| S

    subgraph Server["server.py: MCP server"]
        S[Tool definitions and input schemas]
        S --> T1[list_open_incidents]
        S --> T2[get_service_health]
        S --> T3[add_incident_note]
        H[/health endpoint/]
    end

    T1 --> O
    T2 --> O
    T3 --> O
    O["ops.py: validation and SQL logic"] --> D[("SQLite: incidents.db")]
```

## 2. What happens when you ask a question

```mermaid
sequenceDiagram
    actor User
    participant Agent as agent.py
    participant LLM as Ollama model
    participant MCP as server.py (MCP server)
    participant Ops as ops.py
    participant DB as SQLite

    User->>Agent: "Which critical incidents are open?"
    Agent->>MCP: list tools
    MCP-->>Agent: 3 tools + input schemas
    Agent->>LLM: question + tool list
    LLM-->>Agent: call list_open_incidents(severity=critical)
    Agent->>Agent: clean_args()
    Agent->>MCP: call_tool
    MCP->>Ops: validated arguments
    Ops->>DB: SELECT open incidents
    DB-->>Ops: rows
    Ops-->>MCP: result (or ValueError)
    MCP-->>Agent: result (or readable tool error)
    Agent->>LLM: tool result
    LLM-->>Agent: final answer in plain English
    Agent-->>User: answer
    Note over Agent,LLM: Steps can repeat when the model needs more than one tool
```

## 3. Ways to run it

```mermaid
flowchart TB
    subgraph Local["Local: stdio (default)"]
        A1[agent.py] -->|starts as a child process| S1[server.py]
        S1 --> DB1[(incidents.db)]
    end

    subgraph Docker["Docker: HTTP"]
        A2[agent.py<br/>MCP_SERVER_URL=http://localhost:8080/mcp] -->|HTTP| S2[Container: server.py<br/>port 8080]
        S2 --> DB2[(incidents.db in container)]
        B[Browser or curl] -->|/health| S2
    end
```

## 4. The three tools

| Tool | Type | What it does | Checks |
|---|---|---|---|
| `list_open_incidents` | read | Open incidents, newest first; optional severity filter | severity must be low, medium, high or critical |
| `get_service_health` | read | Error and warning counts, error ratio and a verdict (healthy, degraded, down) for one service over N hours | service must exist; hours 1 to 72 |
| `add_incident_note` | **write** | Saves a short note against an incident, with a timestamp | note not empty, max 500 characters, incident must exist |

## 5. Database (synthetic data)

```mermaid
erDiagram
    services ||--o{ incidents : has
    services ||--o{ logs : produces
    incidents ||--o{ incident_notes : has

    services {
        int id PK
        text name
        text owner
        int tier
    }
    incidents {
        int id PK
        int service_id FK
        text title
        text severity
        text status
        text created_at
    }
    incident_notes {
        int id PK
        int incident_id FK
        text note
        text created_at
    }
    logs {
        int id PK
        int service_id FK
        text level
        text message
        text ts
    }
```

Fresh database: 5 services, 12 incidents (8 open, 4 resolved), 600 log lines. Generated with a fixed random seed, so every run starts with the same data. Delete `incidents.db` to reset it.

## 6. Files

| File | Role |
|---|---|
| `agent.py` | Agent loop: talks to the LLM and calls tools through the MCP client |
| `server.py` | MCP server: defines the three tools and the `/health` endpoint |
| `ops.py` | The real logic: input checks and SQL queries |
| `db.py` | SQLite schema, connection and synthetic data seeding |
| `tests/` | 25 pytest cases: tool logic, MCP calls, agent loop with a mocked model |
| `Dockerfile` | Runs the server over HTTP on port 8080 |

## 7. Design decisions

- **The model never touches the database.** It can only call the three tools, and each tool validates its inputs.
- **Logic is separate from the MCP layer.** `ops.py` holds the SQL, so a real data source (a ticketing API, a log service) can replace SQLite without changing the tool names or the agent.
- **Errors are readable.** Validation failures are returned to the model with the real reason, so it can explain them instead of guessing.
- **Small local models send sloppy arguments** (for example the string `"null"`), so the agent cleans them and the server validates them.
- **Only one write tool.** The agent's instructions say to call `add_incident_note` only when the user asks. That is a prompt instruction, not a hard block.

## 8. Limitations

- All data is synthetic and small.
- The agent has no memory between questions.
- No authentication, no alerting.
- Not deployed to the cloud.
