# Elliot Studio — release evidence

Date: December 13, 2026.

## Executed acceptance

| Check | Result and scope |
| --- | --- |
| Regression suite | 98 passed locally after the final status-evidence addition; initial complete CI passed 97 |
| Native HTTP smoke | 20 real TCP requests, Uvicorn process restart, exact results, receipt verification, MCP credential separation |
| Workflow HTTP smoke | 22 real TCP requests, restart, immutable saved workflow, five tools in two waves, Ed25519 verification and dependency replay |
| Bundled Python SDK | All six recipes executed through `/studio/` over TCP; every exported proof verified |
| Independent MCP client | Official Python SDK 1.29.0 initialized, listed six tools, called a tool and rejected shell access over HTTP and stdio |
| Desktop/mobile browser | Actual Chromium, mounted app, invalid login, native mission, workflow library, recipe validation and execution, proof downloads, API reference, reload and mobile overflow checks |
| Model adapters | HF and local OpenAI-compatible request/response contracts, tool iteration, malformed outputs, timeouts, endpoint and model drift, redirect denial |

Initial complete CI evidence: [run 49124551559](https://github.com/FreddyCreates/Elliot-AI/actions/runs/49124551559), head `8a140a17372b4fc359b7ffc9d477c9f10cfd36cf`. Both backend and browser jobs passed. The browser artifact is `elliot-browser-evidence` (artifact 16680826407), with actual screenshots, proof JSON and the screen recording. The final commit's CI is linked on [PR #2](https://github.com/FreddyCreates/Elliot-AI/pull/2).

## Actual local model inference

[LOCAL-MODEL-VALIDATION.json](LOCAL-MODEL-VALIDATION.json) records an actual Qwen3-0.6B Q8_0 run through llama.cpp on CPU. Elliot received a model-generated tool call, ran `elliot_summarize` over `[10,20,30]`, returned mean 20 and count 3, and received a correct final response on the second model turn. The run took approximately 34 seconds in total and produced a valid receipt and portable signed proof. The first four-thread attempt hit the final-response timeout; both outcomes are preserved. This is an observed local configuration result, not universal model or hosted-provider certification.

## Reproduce

```bash
pip install -r requirements-dev.txt -r requirements-mcp-test.txt
python -m pytest -q
node --check static/app.js
node --check elliot/studio/static/studio.js
python scripts/studio_http_smoke.py
python scripts/studio_workflow_http.py
python scripts/studio_sdk_smoke.py
pip install playwright
python -m playwright install chromium
python scripts/browser_smoke.py
```

Tests create isolated local databases and randomized test credentials. They do not use production data or make hosted model calls. The official SDK is a verification-only dependency, separate from runtime requirements.

## What the evidence establishes

Native calculations, the API lifecycle, persistence, tool scope, browser interactions and exported proof verification were exercised as working software. Model contract tests exercise controlled protocol responses and do not certify every model or provider. Successful local inference, when recorded, applies only to the documented model revision and server configuration. The product is a single-operator workspace. No deployment or competition submission is implied by passing tests.

Sample values in the demo are explicitly synthetic inputs. The Python calculations, stored events, receipts and proof exports produced from them are real. Receipt HMAC and Ed25519 signatures protect record integrity under their respective trusted keys; they do not establish factual truth of arbitrary model prose.
