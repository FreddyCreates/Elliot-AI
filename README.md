# Elliot — AI embodied

A private, single-operator AI workspace with persistent conversations, owner-reviewed tool plans and a first-party MCP server. Not a multi-tenant service.

## Run locally

Python 3.11+; install `pip install -r requirements-dev.txt`. Set a strong `ELLIOT_API_KEY` (24+ characters), optional `ELLIOT_DB` path, and model/provider credentials per `elliot/integrations.py`. Run `uvicorn elliot.main:app --host 127.0.0.1 --port 8000`, open http://127.0.0.1:8000, and connect with the operator key. API docs: `/docs`; MCP: `/mcp` (Bearer operator key). Run `python -m pytest -q`.

This is a recovered development baseline; further security, provider and browser acceptance is required. No live provider or public deployment claim. Do not expose the operator API key to third-party agents.

## External agent access

Set a distinct `ELLIOT_MCP_KEY` (24+ characters). External MCP tools are restricted to deterministic arithmetic, numeric statistics and SHA-256. Memory writes and sandbox execution remain owner-only. Never share the operator credential. MCP supports a JSON-only 2025-03-26 handshake subset; independent client certification remains open.
