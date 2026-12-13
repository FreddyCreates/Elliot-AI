# Models in Elliot Studio

Elliot Studio supports two explicitly configured inference routes: Hugging Face's routed Chat Completions API and a local OpenAI-compatible server such as Ollama or llama.cpp. Both routes use the same approval, tool validation, persistent event log, and signed proof machinery.

The six native recipes work without a model or inference credential. **The release tests exercise model protocol contracts with injected responses. They do not establish a live hosted inference run or the quality of any particular model.** A configured indicator means the operator supplied configuration; it does not mean inference was contacted successfully.

## Hugging Face

Configure these variables in the server process, never in browser code:

```bash
export ELLIOT_MODEL_PROVIDER=huggingface
export ELLIOT_HF_MODEL='YOUR_TOOL_CAPABLE_MODEL:YOUR_PROVIDER'
# Set HF_TOKEN securely in your shell or secret manager.
uvicorn elliot.studio.mount:app --host 127.0.0.1 --port 8000 --workers 1
```

`huggingface` is the default provider. `HF_TOKEN` must be a Hugging Face token with permission to use Inference Providers. Choose a model/provider combination that supports tools from the current [Hugging Face Inference Models catalog](https://huggingface.co/inference/models). The model identifier is operator-selected; Elliot does not silently substitute another model. Availability, context size, supported generation options, and billing depend on the selected provider.

The adapter sends bounded, non-streaming requests to `https://router.huggingface.co/v1/chat/completions`. The model receives the user-approved goal, numeric observations, limit, evidence text, and previous tool results. Read the data before approving a hosted model mission: these approved inputs leave your machine for the configured provider.

Hugging Face documentation: [Chat Completion](https://huggingface.co/docs/inference-providers/en/tasks/chat-completion), [Function calling](https://huggingface.co/docs/inference-providers/en/guides/function-calling).

## Local models: Ollama or llama.cpp

Start a local server with locally installed tool-capable weights and the correct chat template for that model. A model that only produces plain text will fail a mission that concludes without tool evidence; Elliot will report that failure. Ollama can also relay cloud models through its local server: select installed local weights when you require local execution. A loopback address alone does not prove where a downstream server performs inference or whether that server incurs charges.

```bash
export ELLIOT_MODEL_PROVIDER=local
export ELLIOT_LOCAL_MODEL='YOUR_INSTALLED_MODEL'
export ELLIOT_LOCAL_BASE_URL='http://127.0.0.1:11434/v1'
# Optional: set ELLIOT_LOCAL_API_KEY if your local server requires a bearer key.
uvicorn elliot.studio.mount:app --host 127.0.0.1 --port 8000 --workers 1
```

For llama.cpp's server, use its configured port, for example `http://127.0.0.1:8080/v1`, and the model name or alias that server accepts. Elliot does not install or download model weights. Follow the server's installation instructions and the selected model's license and hardware requirements.

Local endpoints must use `http` or `https`, a loopback host (`127.0.0.1`, `::1`, or `localhost`), and the `/v1` base path. URLs with credentials, a query, a fragment, a non-loopback host, or another path are rejected. Redirects and HTTP proxy environment variables are disabled. TLS certificate validation stays enabled. In a container, loopback refers to that container; run the model in the same network namespace or run Elliot directly on the model host. Arbitrary remote OpenAI-compatible endpoints are intentionally outside this adapter's supported configuration.

The local adapter omits `tool_choice` because supported variants differ among local servers. It still sends the three tool schemas, expects Chat Completions `tool_calls`, and validates every returned argument. Official server references: [Ollama OpenAI compatibility](https://github.com/ollama/ollama/blob/main/docs/api/openai-compatibility.mdx), [llama.cpp server](https://github.com/ggml-org/llama.cpp/tree/master/tools/server).

## Approve and run

Use **Model agent** in Studio or create an API mission using `mode: "hf"`. This existing mode name is retained for compatibility and uses the currently selected provider, including `local`.

```json
{
  "goal": "Analyze these response times and identify observations above the limit",
  "mode": "hf",
  "values": [120, 240, 310, 180],
  "limit": 250,
  "evidence": "Sample response times in milliseconds; descriptive analysis only."
}
```

POST this body to `/studio/api/missions`, inspect the returned `spec`, then approve its exact `spec_sha256`. The specification binds the provider kind, endpoint, and model. Changing the endpoint or model after proposal requires a new mission. A change after approval is recorded as a failed turn and no request is sent to the replacement provider.

Advance the approved mission through `/studio/api/missions/{id}/advance` until it stops. The UI and `ElliotClient.run_approved()` drive this loop; there is no unattended background daemon. After a transport failure, inspect the durable mission before retrying. A timed-out or interrupted hosted request may already have consumed provider credits, so recovery is explicit.

## Enforced limits

| Boundary | Behavior |
| --- | --- |
| Model turns | At most 6 per mission, including interrupted attempts |
| Tool calls | At most 3 per model turn |
| Tool scope | `elliot_summarize`, `elliot_threshold`, `elliot_fingerprint` |
| Dataset scope | Supplied structured observations and threshold must match the approved data |
| Final response | Requires at least one committed tool result |
| Completion request | 800 output tokens, non-streaming; 30-second HTTP timeout |
| Runtime turn | 40-second model-turn deadline |
| Response size | At most 150,000 response bytes and 40,000 characters in the model message |
| Failure | Invalid tools, malformed envelopes, redirects, provider errors, and timeouts stop the mission with a recorded failure |

The six-tool native DAG and MCP catalog additionally provide scalar changes, trend fitting, and percentiles. Those expanded tools are available through explicitly approved native workflows and the distinct read-only MCP credential. Model-agent capability remains deliberately bounded to the three original data-audit tools.

The exported proof authenticates the controller's recorded specification, execution trace, and outputs. Native tool results can be recomputed independently. A model's final prose is recorded, not proven correct by its signature; it still needs review.

## Verification

Run `python -m pytest -q` for deterministic runtime and provider contract tests. The dedicated release tests include malformed provider envelopes, a timeout, redirect denial, local URL restrictions, exact model/endpoint approval binding, and iterative model-to-tool exchanges.

For a separately authorized hosted smoke test, `python scripts/studio_live_hf.py` performs real inference only after its explicit live-test opt-in and credentials are supplied. Inspect that script before running it. Do not enable paid inference in CI. The release process does not call it automatically.
