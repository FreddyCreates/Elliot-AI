# Elliot Studio API and Python client

Run the combined application with `python -m uvicorn elliot.studio.mount:app --host 127.0.0.1 --port 8000 --workers 1`.

**Base URL:** `http://127.0.0.1:8000/studio/`  
**Reference:** `/studio/docs`  
**OpenAPI 3.1:** `/studio/openapi.json`

All operator API requests use `Authorization: Bearer <ELLIOT_API_KEY>`. MCP uses a separate `ELLIOT_MCP_KEY`. No client may change the server's provider URL or submit arbitrary Python code.

## Recipes

`GET api/use-cases` returns the six recipe definitions, required inputs, expected outputs and clearly labeled example measurements.

| ID | Required input | Calculation |
| --- | --- | --- |
| `budget-variance` | `baseline`, `values` of matching length | Statistics and total actual-minus-planned variance |
| `latency-slo` | `baseline`, `values`, `limit` | Means, mean change, percentile, observations strictly above the limit |
| `model-benchmark` | `baseline`, `values` | Descriptive comparison of supplied model-evaluation measurements |
| `sales-trend` | Ordered `values`, at least two | Statistics, OLS trend over observation index, percentile |
| `quality-control` | `values`, `limit` | Statistics, upper-tolerance breaches, percentile |
| `campaign-lift` | `baseline`, `values` | Means and descriptive change, without a causal inference |

`percentile` defaults to 95 and accepts 0–100. Observations are finite numbers with magnitude at most 1e12; each array has 1–256 values. Optional `goal` is 3–2000 characters, `evidence` up to 6000. Include units, collection method and known limitations in evidence. Unknown fields and boolean observations are rejected.

## Preview, review, execute, verify

Preview a graph without creating or executing anything:

```bash
curl -sS http://127.0.0.1:8000/studio/api/use-cases/latency-slo/compose \
  -H "Authorization: Bearer $ELLIOT_API_KEY" \
  -H 'Content-Type: application/json' \
  --data-binary @examples/latency.json
```

Create a persistent mission with the same JSON body at `POST api/use-cases/latency-slo/missions`. The response includes `id`, immutable `spec`, `spec_sha256`, and state `awaiting_approval`.

1. Inspect the returned specification and graph, including every tool argument.
2. Send `POST api/missions/{id}/approve` with `{"spec_sha256":"<returned digest>"}`. A stale digest or repeated approval returns 409.
3. Send `POST api/missions/{id}/advance` while the returned state is `ready`. Each request executes and commits one bounded wave or model turn.
4. Read `GET api/missions/{id}` for durable state, event trace, final output and receipt verification.
5. Download `GET api/missions/{id}/proof`. Obtain `GET api/proof/key` through a trusted channel and pin that public key independently.

Requests do not start an unattended background worker. The browser and Python client drive the same step endpoint. If a transport fails, read the durable mission before attempting another step; do not blindly replay a request. A running lease expires after 90 seconds. An expired mission must be explicitly recovered and resumed.

## Python integration

The repository includes `elliot.studio.client.ElliotClient`, a small synchronous HTTP client with `status`, `use_cases`, `create_use_case`, `create`, `get`, `approve`, `advance`, `run_approved`, `proof`, and `public_key` methods. It uses `httpx`, closes its connections as a context manager, and raises HTTP errors without hidden retries.

```python
import os
from elliot.studio.client import ElliotClient

with ElliotClient('http://127.0.0.1:8000/studio/', os.environ['ELLIOT_API_KEY']) as client:
    mission = client.create_use_case(
        'budget-variance', baseline=[1200, 800, 450, 300],
        values=[1300, 820, 470, 310],
        goal='Compare the planned and actual installation costs',
        evidence='Sample USD line items: labor, freight, lodging, supplies.',
    )
    # Present mission['spec'] to the person authorizing the work.
    client.approve(mission['id'], mission['spec_sha256'])
    result = client.run_approved(mission['id'])
    assert result['state'] == 'completed'
    # Native result: planned 2750, actual 2900, variance 150, change 5.4545...%.
    signed_proof = client.proof(mission['id'])
```

`run_approved` never approves the mission itself. It returns any state other than `ready`, including interrupted or failed. Applications must inspect the returned state. The default client bound is 16 advances and accepts at most 32.

## Endpoint map

| Method and path | Purpose |
| --- | --- |
| `GET health` | Basic service/configuration health |
| `GET api/status` | Python, model configuration, tools and storage status |
| `GET api/use-cases` | Practical recipes and examples |
| `POST api/use-cases/{id}/compose` | Validate and preview a workflow |
| `POST api/use-cases/{id}/missions` | Create a recipe mission awaiting approval |
| `GET / POST api/missions` | List / create native, model or custom graph missions |
| `GET api/missions/{id}` | Read state and event history |
| `POST api/missions/{id}/approve` | Approve an exact specification digest |
| `POST api/missions/{id}/advance` | Execute the next approved bounded step |
| `POST api/missions/{id}/recover` | Recover an expired running lease |
| `POST api/missions/{id}/resume` | Resume interrupted work explicitly |
| `POST api/missions/{id}/cancel` | Stop a mission and retain its evidence |
| `GET api/missions/{id}/proof` | Export an Ed25519 signed evidence package |
| `GET api/proof/key` | Controller verification key |
| `GET / POST api/workflows` | List / save immutable workflow definitions |
| `GET api/workflows/{id}` | Read a saved definition |
| `POST api/workflows/{id}/missions` | Instantiate a saved definition |
| `POST api/workflows/compose/comparison` | Build a baseline/current comparison graph |
| `POST mcp` | Authenticated stateless JSON-RPC MCP tools |

## MCP: independent agent integration

Supported tools: `elliot_summarize`, `elliot_threshold`, `elliot_fingerprint`, `elliot_delta`, `elliot_trend`, `elliot_percentile`. They act only on supplied inputs. The HTTP protocol supports 2025-06-18 and 2025-03-26, with JSON responses; no SSE push or OAuth.

Initialize:

```bash
curl -sS http://127.0.0.1:8000/studio/mcp \
  -H "Authorization: Bearer $ELLIOT_MCP_KEY" \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  --data '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"your-agent","version":"1"}}}'
```

Then send `notifications/initialized` without an ID, followed by `tools/list` or `tools/call`. Subsequent requests include `MCP-Protocol-Version:2025-06-18`. Example tool call:

```json
{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"elliot_threshold","arguments":{"values":[120,240,310,180],"limit":250}}}
```

Expected calculation: one exceedance at zero-based index 2, value 310, fraction 0.25. Tool failures use `isError:true`; protocol errors use JSON-RPC errors. HTTP status 202 is reserved for accepted notifications. GET/DELETE return 405.

For stdio, launch `python -m elliot.studio.mcp_server` from the installed repository. No bearer token is needed for a local subprocess exposing pure supplied-input tools. Only newline-delimited JSON-RPC goes to stdout.

## Evidence tests

`python scripts/studio_sdk_smoke.py` uses the bundled Python client against a real local TCP server, runs all six recipes, verifies their signed proofs, and uses the official MCP Python SDK to initialize/list/call tools over both HTTP and stdio. Install optional verification dependencies with `pip install -r requirements-mcp-test.txt`. This test does not make model-provider requests.

## Limits and deployment scope

Single operator, one controller process per SQLite database. Graphs have up to 12 nodes, width 4, depth 6; model missions have at most 6 turns, bounded tool calls and response sizes. Store the databases and signing keys on private persistent storage. Add TLS, rate limits and separate instances before giving access to separate operators.

References: [Hugging Face function calling](https://huggingface.co/docs/inference-providers/en/guides/function-calling), [MCP Streamable HTTP and stdio](https://modelcontextprotocol.io/specification/2025-06-18/basic/transports).
