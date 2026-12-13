> Historical review notes. The owner subsequently authorized finishing and merging this release. See [current validation](RELEASE-VALIDATION.md) and [release status](RELEASE-GATES.md) for the latest evidence and remaining deployment/submission steps.

# Elliot Studio 0.3 — Durable workflow runtime

Review candidate, December 13, 2026. No remote repository mutations, merges, deployments, paid inference or competition submissions were made in this iteration.

## Repository baseline

- Repository: https://github.com/FreddyCreates/Elliot-AI
- Existing draft: https://github.com/FreddyCreates/Elliot-AI/pull/1
- Inspected competition head: `a2e4a995195c27b0706a5d29376f5d42d9c7ee16` (`feat/elliot-agent-stack48`).
- Main: `9c4f617790812292bf2b5a798c0a2006fe5bbd7c`.
- Existing baseline GitHub Actions run 49007808862: backend and browser jobs reported success. These are NOT results for this local overlay.
- Direct GitHub checkout failed because github.com could not resolve from the container. The connector's pinned tree was inspected; it has none of the new overlay source paths. The full original application regression suite and combined mount on the exact branch were not executed locally. Recheck branch head before applying.

The supplied patch is a **complete cumulative Studio overlay**, superseding the previous Studio 0.2 patch. Apply once to the inspected competition branch (or rebase/review if it has moved). Do not apply both patches. No existing baseline files are replaced. `elliot.studio.mount:app` preserves the original API, UI and graph/proof features and mounts Studio at `/studio/`. Standalone Studio is also usable. The original runtime and Studio use separate SQLite databases; this is not yet a unified storage migration.

## What works

- Original Studio native audit, HF iterative function-calling adapter, HTTP/stdio MCP, owner auth, bounded turns, lease recovery and HMAC receipts retained.
- New `elliot.workflow.v1` DAG engine: up to 12 nodes, width 4, depth 6; explicit whole-argument references `{"$ref":"node.field"}`; rejects cycles, unknown tools/references, mismatched reference types and malformed input. No shell or executable user code. All tools are pure supplied-input Python functions. Parallel workers are local threads, not separately hosted agents or independent LLMs.
- One dependency wave per durable turn; results commit atomically. A failed sibling discards that wave. Persisted successful waves are not repeated after restart. Each mission requires the exact spec digest approval, including graph and supplied data; two spare attempts per workflow are budgeted for interruptions. No unbounded background daemon.
- Immutable, authenticated SQLite workflow library (100 definitions). Store, list, retrieve and instantiate a definition; each run has its own mission and approval. Definitions contain the supplied concrete inputs, not a generalized parameterized template system. The UI supports loading and editing JSON to make new definitions.
- Six native tools shared by workflow engine and MCP: summary, threshold, fingerprint, delta, ordinary least squares trend, linearly interpolated percentile. Model scope remains the original three tools, deliberately not expanded. Model-produced final narrative still is not automatically fact-checked. Numeric tools use ordinary Python numeric/statistical operations, not arbitrary-precision guarantees.
- Ed25519 signed portable terminal evidence, independently pinned public key, deterministic replay and approved graph-reference trace verification. Separate 0600 proof key persists next to the SQLite file. This authenticates the controller's record; does not independently attest model inference, physical truth, or hardware. Replays use the same pure tool implementation. Pin a trusted public key outside the exported bundle. Back up DB and both private keys; never publish private keys.
- Browser UI includes graph composer, saved definitions, pending/committed node cards, mission history, native/HF modes, raw receipt, signed proof and public key download. Actual browser navigation to the local server was blocked by administrator policy; no visual/browser acceptance claim for Studio 0.3.

## Run standalone

Python 3.11+ (tested on 3.13.5). From extracted bundle or repo root:

```sh
python -m venv .venv
. .venv/bin/activate
pip install -r requirements-studio.txt
export ELLIOT_API_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
export ELLIOT_MCP_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
uvicorn elliot.studio.api:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000/ and enter the operator key. Select Native workflow, supply baseline `[180,200,240,220]`, current `[120,240,310,180]`, limit `250`, and an objective. Compose the graph, save definition if desired, create mission, inspect the scope and approve. Expect five committed tool nodes in two waves. Data are synthetic acceptance inputs. For combined app after approved patch integration, install baseline requirements too and start `uvicorn elliot.studio.mount:app --host 127.0.0.1 --port 8000`; Studio is at `/studio/`. The combined app was not executed here.

Set `ELLIOT_STUDIO_DB` for a private persistent location (default `data/elliot-studio.sqlite3`). Configure trusted hosts/origins, TLS, persistent storage, edge request/rate limits and private access before remote exposure. Single operator; do not share the operator key or advertise a public multi-tenant deployment. HTTP MCP uses its distinct credential and `Accept: application/json, text/event-stream`; stdio launch: `python -m elliot.studio.mcp_server`. Tested legacy MCP versions 2025-06-18 and 2025-03-26 with custom clients; independent official SDK compatibility and current protocol certification remain open.

## APIs

Authenticated endpoints: GET/POST `/api/workflows`, GET `/api/workflows/{wid}`, POST `/api/workflows/compose/comparison`, POST `/api/workflows/{wid}/missions`, GET/POST `/api/missions`, GET `/api/missions/{mid}`, POST `/api/missions/{mid}/approve`, `/advance`, `/recover`, `/resume`, `/cancel`, GET `/api/missions/{mid}/proof`, GET `/api/proof/key`. See Pydantic models and tests for exact bodies. The read-only MCP surface exposes no saved workflows, workspace state or key material.

HF adapter uses the documented Hugging Face router `https://router.huggingface.co/v1/chat/completions`, with `HF_TOKEN` and `ELLIOT_HF_MODEL` set server-side. A compatible model/provider and explicit cost approval are required. No live HF call was made. The provider contract is tested with MockTransport only. `scripts/studio_live_hf.py --approve-provider-use` is an opt-in smoke check; no fallback fabricates answers.

## Evidence, tests and reproduction

```sh
python -m pytest -q tests/test_studio.py tests/test_studio_workflow.py
python scripts/studio_http_smoke.py
python scripts/studio_workflow_http.py
python -m elliot.studio.portable evidence/workflow-proof.json --public-key "$(python -c 'import json;print(json.load(open("evidence/workflow-public-key.json"))["public_key"])')"
node --check elliot/studio/static/studio.js
```

- 29 local tests passed (16 regression + 13 new workflow cases). Actual four-thread barrier test, typed graph denials, atomic failure, expired-lease recovery, immutable library restart, stale approval, MCP credential separation and signed evidence tamper rejection. Re-signing a trace with a numerically correct but unauthorized dependency is rejected.
- 42 actual TCP HTTP requests: 22 workflow requests and 20 original audit requests across two separate real Uvicorn restart tests. Persisted missions and definitions survived. All five graph nodes and signature verified; MCP returned actual trend calculation and expanded six-tool catalog. No live provider calls.
- Output: baseline mean 210; current mean 212.5; difference +2.5; +1.190476%; current sample p95 299.5 (linear interpolation); one observation above 250. Synthetic input, not production telemetry or predictive inference.
- `evidence/workflow-proof.json` and `evidence/workflow-public-key.json` are a real local test export and its separately fetched public key. The included key is for reproducing test verification, not an external production trust anchor. Test private keys were ephemeral and are not included.
- Browser run: `ERR_BLOCKED_BY_ADMINISTRATOR` on initial navigation; script includes the new workflow flow for independent desktop/mobile certification. Python compile and JS syntax pass. Installed dependency versions in `evidence/environment.json`; actual Uvicorn 0.48.0 and pytest 9.0.2 differ from requirements pins. Clean pinned-environment install not certified.

## Release gates

Review approval and application to current repository head; combined regression and browser tests on exact candidate; official external MCP client compatibility; explicit live HF authorization and validation; isolated arbitrary Python sandbox (existing Sandcovery adapter is in the original app, not verified here); separate worker processes if needed; security review, persistent hosted environment, approval for deployment. No automatic publication or submission. No claim of full multi-agent autonomy, independent VM execution, certified model inference or multi-tenant production readiness.

