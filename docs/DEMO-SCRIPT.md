# Elliot AI demo script

Target recording: approximately 3 minutes 30 seconds. Record the real app with synthetic example data, hide operator keys, and keep the terminal output readable. The samples below are demonstration inputs, not customer or provider performance data.

## 0:00–0:25 — Problem and product

Show the cover, then the actual Studio.

“Elliot is an agent Studio and reusable tool API for operational analysis. A useful result needs more than an answer: the operator needs to see the approved inputs, the tools that ran and a record that can be checked later.”

## 0:25–1:25 — Run a useful workflow

Choose the latency SLO recipe. Use these sample response times in milliseconds:

```json
{"baseline":[180,200,240,220],"values":[120,240,310,180],"limit":250,"percentile":95,"goal":"Check the sample latency distribution against a 250 ms limit","evidence":"Synthetic latency sample for the Elliot competition demonstration"}
```

Review the inputs and the proposed graph. Show that the mission awaits approval. Approve the exact specification and run the workflow. Inspect the calculated mean, the p95 sample percentile and observations above the limit. Explain that these are Python calculations over the supplied observations, not an invented model response. A sample p95 is a descriptive statistic, not a service reliability guarantee.

## 1:25–1:55 — Show persistence and proof

Refresh the page, reopen the same mission from history, inspect the recorded tool trace, and download its proof. Show the proof verification result. Explain that the signature binds the export to the signing key and deterministic replay checks the recorded calculations. A verifier must trust the expected public key separately.

## 1:55–2:35 — Show API and MCP reuse

Open the API reference. Show `GET /api/use-cases` and the recipe mission endpoint. Show the separate MCP connection instructions and `tools/list`. Call `elliot_percentile` with the same sample through MCP so judges see a real reusable tool, then show the structured result. The Studio and MCP share the tool implementations.

## 2:35–3:05 — Explain model support accurately

Show the model validation evidence. The recorded Studio workflow uses the native engine. Separately, a real local Qwen3-0.6B Q8_0 model running through llama.cpp on CPU selected `elliot_summarize` for `[10,20,30]`, received Python's mean `20` and count `3`, and returned the correct mean in its second turn. The signed export verified and its deterministic tool result replayed.

Say: “This demonstrates one tested local model configuration. The Hugging Face hosted adapter has contract tests, while hosted inference remains unverified. The local validation record includes the pinned model and runtime, timings, proof and an earlier timeout.”

Do not present the native browser recording as the local inference run. The separate evidence identifies exactly what ran.

## 3:05–3:30 — Business value and close

“Developers can embed Elliot in operational apps for budget comparisons, latency checks, benchmark analysis and trend reporting. Teams get a visible approval boundary and durable, replayable results. We plan to offer managed operation and team controls while keeping the underlying toolkit useful for self-hosting.”

End on the actual source link and application URL. Make the final frame readable for several seconds.

## API demonstration

Set `ELLIOT_BASE` to the real Studio URL (for the combined app, end it in `/studio`). Set the operator key in a local environment variable without showing its value in the recording.

```bash
curl -fsS "$ELLIOT_BASE/api/use-cases" \
  -H "Authorization: Bearer $ELLIOT_API_KEY"

curl -fsS "$ELLIOT_BASE/api/use-cases/latency-slo/missions" \
  -H "Authorization: Bearer $ELLIOT_API_KEY" \
  -H 'Content-Type: application/json' \
  --data '{"baseline":[180,200,240,220],"values":[120,240,310,180],"limit":250,"percentile":95,"goal":"Check sample latency","evidence":"Synthetic demo sample"}'
```

The creation response is an unapproved mission. Approval and advancement remain explicit steps. Use the API reference for the returned mission ID and specification digest.

## MCP demonstration

The MCP key is separate from the operator key. Negotiate the protocol and list the tools before making the call. Use the protocol version advertised by the running server.

```bash
curl -fsS "$ELLIOT_BASE/mcp" \
  -H "Authorization: Bearer $ELLIOT_MCP_KEY" \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -H 'MCP-Protocol-Version: 2025-06-18' \
  --data '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"elliot-demo","version":"1.0"}}}'

curl -fsS "$ELLIOT_BASE/mcp" \
  -H "Authorization: Bearer $ELLIOT_MCP_KEY" \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -H 'MCP-Protocol-Version: 2025-06-18' \
  --data '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"elliot_percentile","arguments":{"values":[120,240,310,180],"percentile":95}}}'
```
