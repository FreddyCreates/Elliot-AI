<p align="center"><img src="docs/assets/elliot-launch.png" alt="Elliot AI — Build agents. Run tools. Keep the proof." width="100%"></p>

# Elliot AI · Studio, API & MCP

**Turn measurements into reviewable decisions. Keep the evidence behind every run.**

Elliot is an agent workspace and Python toolkit for teams that need to know what an agent actually did. Bring your measurements, choose a workflow, review the exact plan, and execute real Python tools. Elliot stores the inputs, approvals, tool results and outcome, then exports a signed evidence package you can check offline.

Use the same engine through a responsive Studio interface, an HTTP API, a Python client, or a first-party MCP server. Connect a tool-capable Hugging Face model or a local OpenAI-compatible model server when you want a model to select tools. Native workflows run without an inference account.

**[Watch the 3:30 demo](docs/assets/elliot-demo.mp4) · [Pitch deck](docs/elliot-pitch.pdf) · [Quick start](#run-elliot) · [API guide](docs/API.md) · [Competition entry](docs/SUBMISSION.md)**


## Try Elliot in your browser

**[Launch Elliot — AI embodied](https://elliot-ai-wine.vercel.app)** · [Hosted API docs](https://elliot-ai-wine.vercel.app/docs) · [Hosted verification](https://github.com/FreddyCreates/Elliot-AI/actions/runs/49127154559)

The hosted device workspace runs SmolLM2-135M-Instruct ONNX on the user's device, downloads the model on first use, and keeps chats and notes in browser-local storage. Live Chromium acceptance generated the reply “The capital of France is Paris.” Hosted Python MCP and the bounded graph returned 15 for the test mean. The hosted edition has unsigned result digests and mathematical checks; the self-hosted Studio below supplies durable SQLite, scoped credentials, model-driven tools and signed portable evidence. No remote sandbox or hosted paid inference is enabled in the browser edition.

## Useful from the first run

| Workflow | Supply | Elliot produces |
| --- | --- | --- |
| Budget variance | Baseline costs and current costs | Totals, absolute and percentage variance |
| Latency SLO | Baseline/current response times and target latency | Mean change, sample percentile, threshold breaches |
| Model benchmark | Baseline and candidate measurements | Comparable statistics and measured change |
| Sales trend | Ordered revenue observations | Summary, fitted trend and sample percentile |
| Quality control | Measurements and an upper limit | Variation, percentile and out-of-limit observations |
| Campaign lift | Baseline and current campaign measurements | Summaries and descriptive change |

These are calculations over data you provide. The sample inputs are labeled examples; connect your own telemetry, exports or application through the API. Trend fitting and descriptive change do not establish causation or statistical significance.

## What makes it useful

- **A real execution loop.** Plan → review → exact-digest approval → bounded execution → evidence. Native graphs run dependent waves of Python tools; model missions iterate between model responses and validated tool calls.
- **Persistent work.** SQLite WAL stores missions, events, workflow definitions and model exchanges. Reopen Studio or restart the process and inspect the same run. Expired executions require explicit recovery.
- **Reusable tools.** Statistics, thresholds, SHA-256, scalar comparison, ordinary least squares trend and interpolated percentiles are available through both Studio workflows and MCP.
- **Portable evidence.** Internal HMAC receipts protect stored outcomes. Ed25519 exports bind the specification and trace to a controller identity; offline verification also replays native tool calculations.
- **Practical boundaries.** Separate operator and MCP credentials, bounded inputs, explicit tool schemas, finite execution budgets, origin/host checks and visible failure states.

## Inside Studio

![Elliot Studio with six practical workflows](docs/assets/studio-home.png)

Actual Chromium screenshot from acceptance testing. The completed budget workflow, trace and export controls are shown in [this result screenshot](docs/assets/studio-results.png). Inputs in the recording are labeled sample data.

## Run Elliot

Python 3.11+ and a local shell:

```bash
python -m venv .venv
. .venv/bin/activate
pip install -r requirements-dev.txt

export ELLIOT_API_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
export ELLIOT_MCP_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
export ELLIOT_DB=data/elliot.sqlite3
export ELLIOT_STUDIO_DB=data/studio.sqlite3

python -m uvicorn elliot.studio.mount:app --host 127.0.0.1 --port 8000 --workers 1
```

Open **http://127.0.0.1:8000/studio/**. Connect with your operator key, choose a use case, replace the example inputs, review the mission and select **Approve & run**. The original conversation workspace remains available at `/`.

Your operator key is the value of `ELLIOT_API_KEY` in the shell that started Elliot. Keep it private. Studio holds it only in tab memory; reconnect after a reload. `.env.example` documents the available configuration but is never loaded implicitly.

### Start with the API

The Studio base URL is `http://127.0.0.1:8000/studio/` when using the combined app. API documentation is at `/studio/docs`; the OpenAPI schema is at `/studio/openapi.json`.

```python
import os
from elliot.studio.client import ElliotClient

with ElliotClient("http://127.0.0.1:8000/studio/", os.environ["ELLIOT_API_KEY"]) as elliot:
    mission = elliot.create_use_case(
        "latency-slo",
        values=[120, 240, 310, 180],
        baseline=[180, 200, 240, 220],
        limit=250,
        percentile=95,
        goal="Review service latency against our 250 ms target",
    )
    print(mission["spec"])  # Review this exact plan before approval.
    elliot.approve(mission["id"], mission["spec_sha256"])
    completed = elliot.run_approved(mission["id"])
    print(completed["state"], completed["final"])
    signed_proof = elliot.proof(mission["id"])
```

Try the complete command-line example with your data:

```bash
python examples/run_use_case.py latency-slo examples/latency.json
# After reviewing the inputs, explicitly authorize a new run:
python examples/run_use_case.py latency-slo examples/latency.json --approve
```

The client does not silently approve a mission, retry failed network requests, or recover interrupted work. See [API.md](docs/API.md) for the complete lifecycle and MCP examples.

## Connect models

Hugging Face uses its OpenAI-compatible chat completion router. Configure a model that supports function/tool calling and your own token:

```bash
export HF_TOKEN='<your-token>'
export ELLIOT_HF_MODEL='<tool-capable-model-id>'
```

Select the model mode in Studio. The runtime requires real tool output before accepting a final answer, validates tool names and arguments, preserves tool-call IDs and model usage, and stops on malformed responses or an exhausted budget. Model configuration is pinned to each approval. Changing it requires a new mission.

Local models can be served through a loopback OpenAI-compatible endpoint; see [the model guide](docs/MODELS.md). **Actual local inference verified:** Qwen3-0.6B Q8_0, downloaded from Hugging Face and served by llama.cpp on CPU, selected an Elliot Python tool, consumed its result and returned the correct final answer. The two-turn run completed in approximately 34 seconds and exported a valid signed proof. [Exact revision, checksums, configuration and evidence](docs/LOCAL-MODEL-VALIDATION.json) include an earlier timeout as well as the successful run.

Both adapters also have protocol and failure-path tests. The hosted Hugging Face endpoint still requires a compatible configured model and an owner-supplied token; no hosted inference was billed or certified in this release. Compatibility is specific to each model and server configuration. Remote requests can consume provider credits.

## Use Elliot as an MCP toolkit

Local stdio configuration, with the repository installed and the working directory set to its root:

```json
{
  "mcpServers": {
    "elliot": {
      "command": "python",
      "args": ["-m", "elliot.studio.mcp_server"]
    }
  }
}
```

For HTTP clients, connect to `/studio/mcp` with the separate `ELLIOT_MCP_KEY`. Send `Accept: application/json, text/event-stream`; negotiate version `2025-06-18` or `2025-03-26`. This is a stateless Streamable HTTP implementation with JSON responses and a stdio transport. HTTP GET/DELETE return 405; server push and OAuth are outside this release.

External MCP clients receive only pure tools operating on supplied inputs. They do not inherit operator mission management or memory access.

## Evidence and verification

```bash
python -m pytest -q
node --check static/app.js
node --check elliot/studio/static/studio.js
python scripts/studio_http_smoke.py
python scripts/studio_workflow_http.py

# Chromium acceptance, including desktop/mobile Studio and proof export:
pip install playwright
python -m playwright install chromium
python scripts/browser_smoke.py
```

The HTTP acceptance tests start a real Uvicorn process, execute Python tools through TCP, restart the process between turns, check persisted results, and exercise MCP initialization/list/call with credential separation. Browser acceptance exercises both the original workspace and Studio in CI. No paid model calls run in CI.

Pin the controller public key independently before verifying an exported bundle. A signature proves the trusted controller signed the record; it does not prove model output is correct or provide hardware attestation. Back up the database together with its `.receipt-key` and `.proof-key` files.

## Hosting

The included Dockerfile serves both interfaces. Mount durable private storage at `/data`, pass distinct credentials, and explicitly allow your hostname in `ELLIOT_STUDIO_HOSTS`. Use TLS and request limiting at your hosting edge. Keep one Uvicorn worker and one controller per database. This release is a single-operator workspace; separate instances isolate separate operators.

```bash
docker build -t elliot-ai .
docker run --rm -p 127.0.0.1:8000:8000 \
  -e ELLIOT_API_KEY -e ELLIOT_MCP_KEY \
  -v elliot-data:/data elliot-ai
```

Provider keys, database files and signing keys stay out of source control. A public competition demo should use a separate instance and non-sensitive sample data. Deployment and repository visibility are controlled by the owner.

## Agent Stack 48

Elliot connects the two tracks: a measurable numeric-review workflow for **Specialized AI Agents**, and a reusable API, SDK and MCP toolkit for **Tools & Toolkits for AI Agents**. The demo focuses on actual tool execution, persistent state and independently checkable calculations. [Submission materials and official requirements](docs/SUBMISSION.md) describe the scope and evidence.

Built by Alfredo Medina Hernandez / Medina Labs.

### Downloadable intelligence

The browser model selector includes SmolLM2 135M (~137 MB), SmolLM2 360M (~363 MB), Qwen2.5 0.5B (~512 MB), and Qwen2.5 1.5B (~1.58 GB), using public ONNX q8 weights via Transformers.js. Runtime/tokenizer assets are additional. Selection is device-local; switching releases the current worker, and browser caching may reuse weights. Larger models require more memory and may fail on mobile. The original 135M path has prior live evidence; each additional model needs its own inference acceptance. All models receive Elliot platform context; no fine-tuning or guaranteed instruction following is claimed.

### Model-to-tool harness

The hosted model planner consumes the same first-party tool schemas as MCP (`GET /api/public/capabilities`). Explicit arithmetic/statistics/hash requests route deterministically into a reviewed plan, labeled runtime-routed rather than model-generated. Other Work prompts use the selected model to produce bounded JSON; unsupported tools and malformed arguments are rejected. Review and execute the exact plan, then select **Explain result with selected AI** to feed actual tool results back into the model. Capability questions are answered by the platform from its manifest, labeled runtime capabilities. No remote worker or autonomous write access is enabled.

## Model engineering workspace (research candidate)

Model Studio imports safetensors files for bounded local F32/F16/BF16 inspection, bit-plane counts, distributions, and actual block-packed INT4/INT8/mixed reference-codec experiments. It reports packed bytes including metadata and decoded reconstruction error. It does not convert the full model to executable ONNX or establish inference quality or acceleration. Benchmark Studio records model-load and generation wall time, estimated re-tokenized output throughput, and origin storage estimate; RAM and quality remain separately unmeasured. IndexedDB stores user-selected weights, documents and research receipts. Local lexical retrieval can augment chat; the analyst and critic use two sequential inference passes on recorded measurements. A same-origin `window.ElliotSDK` exposes the selected local runtime and research primitives. See tests and release evidence; this is a research candidate, not an inference-quality comparison with Hermes.

### MatDaemon compute plane

Elliot calls the original MatDaemon SDK pinned to `deefe2aa5e2d75087e121560cea3d5571b8e03f5`. Work, public deterministic MCP and the scoped private controller expose `matrix_multiply`, `attention_block`, and `vector_rank`. For example, in chat: `matrix_multiply {"a":[[1,2]],"b":[[3],[4]]}`. Review the plan before execution. The adapter uses bounded NumPy CPU inputs and a separate numerical reference check. No GPU, remote VM, model inference acceleration or model quality improvement is claimed. Browser-local inference remains independent. Matrix data submitted to hosted tools is sent to the server.

## Persistent Python background engine

The private controller serves /api/daemon/* under a separate ELLIOT_DAEMON_KEY (24+ characters, distinct from owner and MCP credentials). Set ELLIOT_DAEMON_ORIGINS to the exact allowed browser origins. Run the HTTP controller and `python -m elliot.daemon_worker` as separate processes against the same persistent ELLIOT_DB volume. Use TLS on non-loopback hosts. The Subagents sheet pairs to that private origin using an in-memory credential, prepares a plan with the selected local model or explicit tool routing, and submits only after reviewing the exact digest. The host runs trusted bounded Python and MatDaemon tools, not arbitrary code; leases, cancellation, durable results and controller HMAC receipts persist independent of the browser. Reconnect to view jobs. No public anonymous job queue, VM attestation, or automatic remote provisioning is provided.

## Research output gates

Model Studio includes a disposable local numerical worker to measure sampled matrix-vector output error after real INT4/INT8 mixed packing. A fixed threshold sweep is selected using training activations, then evaluated once against separate held-out activations. Users can supply real activation vectors or use labeled deterministic synthetic probes. Source sample and supplied activation hashes are retained in the local research receipt. A pass requires reduced packed bytes versus INT8 and worst held-out output relative L2 below the requested budget. No checkpoint is rewritten. The frozen five-prompt benchmark measures actual local responses and timing, with exact-match scoring; it is a smoke evaluation, not a general quality score. Same-origin SDK methods: `layerResearch(values, cols, target, activations)` and `benchmarkSuite()`. The numerical worker is not a security sandbox or a remote autonomous agent.

An imported matrix tensor can now be explicitly delegated to the Atomic researcher via the same persistent local subagent inbox. The typed grant binds the stored file, tensor, start, columns and error budget; the numerical worker returns a stored research receipt and importable conversation delivery. The Stop control terminates active computation; interrupted browser jobs are not silently replayed. Delegated mode uses frozen synthetic probes; direct studies accept activation vectors. No arbitrary file access or network tools are granted to the researcher.
