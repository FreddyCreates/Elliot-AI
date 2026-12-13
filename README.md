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

## Portable proof

Completed/failed/interrupted missions with valid internal receipts can export a signed evidence package from Work or `GET /api/tasks/{id}/export`. Pin the controller Ed25519 public key independently (`GET /api/proof/key`, owner access). Verify offline with `python -m elliot.proof task-proof.json --public-key <trusted-64-hex-key>`. The verifier checks the signed envelope, receipt digests, and graph algebraic postconditions without invoking graph execution. Other outcomes are signed controller records only. Protect and back up the separate `.proof-key` with the database and HMAC key. Do not share proof bundles containing private objectives or outputs unless intended.

## Vercel device workspace

Hosted app.py uses browser-local conversations and notes (not cloud synced), SmolLM2-135M-Instruct ONNX inference on first use, and stateless public deterministic Python/MCP tools. Work graph results have unsigned digests and mathematical checks. The durable private controller and its Ed25519 signed evidence remain available via elliot.main. Remote workers are not exposed publicly. Browser model quality and performance depend on device and network. Live acceptance required.
