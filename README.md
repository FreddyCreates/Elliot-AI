# Elliot — AI embodied

A private, single-operator AI workspace with persistent conversations, owner-reviewed tool plans and a first-party MCP server. Not a multi-tenant service.

## Run locally

Python 3.11+; install `pip install -r requirements-dev.txt`. Set a strong `ELLIOT_API_KEY` (24+ characters), optional `ELLIOT_DB` path, and model/provider credentials per `elliot/integrations.py`. Run `uvicorn elliot.main:app --host 127.0.0.1 --port 8000`, open http://127.0.0.1:8000, and connect with the operator key. API docs: `/docs`; MCP: `/mcp` (Bearer operator key). Run `python -m pytest -q`.

This is a recovered development baseline; further security, provider and browser acceptance is required. No live provider or public deployment claim. Do not expose the operator API key to third-party agents.

## External agent access

Set a distinct `ELLIOT_MCP_KEY` (24+ characters). External MCP tools are restricted to deterministic arithmetic, numeric statistics and SHA-256. Memory writes and sandbox execution remain owner-only. Never share the operator credential. MCP supports a JSON-only 2025-03-26 handshake subset; independent client certification remains open.

## Evidence and recovery

The Work page supports owner-authored computation without an inference credential. Approvals bind the exact displayed plan digest. Receipts use a separate 0600 controller key, not the operator credential; back up the database and sibling .receipt-key together. On single-controller restart, running missions become interrupted; external effects may need manual reconciliation and are never automatically replayed. Controller HMAC is not independent verification or hardware attestation.

Run only one worker process. Use private persistent storage, TLS and request/rate limiting at the edge. This is a single-operator release candidate, not a certified public multi-tenant service.

## Native bounded work graph

The Work page's Parallel analysis action produces a reviewable numeric graph: sum, count, min and max branches, then a dependent mean. The original graph engine supports up to 12 typed nodes, width 4, depth 6, exact rational arithmetic, explicit references and algebraic checks before reporting a node. It runs in local threads, not separate VMs; it does not claim model reasoning or autonomous recursion. External MCP clients may call the same bounded read-only graph tool.
