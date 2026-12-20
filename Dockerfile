FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    MCP_TRANSPORT=streamable-http \
    INCIDENT_DB=/tmp/incidents.db

WORKDIR /app
COPY requirements.txt .
# only the server needs mcp; skip test/agent deps in the image
RUN pip install --no-cache-dir "mcp>=2.0,<3"
COPY db.py ops.py server.py ./

RUN useradd --create-home appuser
USER appuser

# Cloud Run sets PORT (default 8080)
EXPOSE 8080
CMD ["python", "server.py"]
