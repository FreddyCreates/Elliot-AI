# Elliot Studio release status — December 13, 2026

## Verified release candidate

- 98 regression tests passed locally and on GitHub Actions.
- Real HTTP, process restart, persisted workflow state and signed export verification passed.
- All six use cases ran through the bundled Python client over TCP at the combined `/studio/` endpoint.
- Official MCP Python SDK 1.29.0 exercised HTTP and stdio transports, including unauthorized-tool denial.
- Actual Chromium desktop/mobile tests passed; screenshots and an MP4 screen recording were captured.
- Actual local Qwen3-0.6B inference completed through the agent runtime with a Python tool call, correct final answer and valid signed proof. Hosted Hugging Face integration has contract coverage; no hosted inference was run.

Full evidence and exact tested revision: [RELEASE-VALIDATION.md](RELEASE-VALIDATION.md).

## Owner-controlled release steps

Merge was authorized in the current work session. Deployment and public repository visibility remain separate owner decisions. No paid inference is run in CI. A competition submission additionally needs an accessible application URL and an authenticated team submission.

The supported operating scope is one operator and one controller per persistent SQLite database. Native tools execute supplied-input numerical work; they do not retrieve live business data. A signed controller record is not hardware attestation. Isolate judge/demo data from private operator data.

## Historical development log

# Release gates — December 12, 2026

Recovered baseline: 019a1cfc0fd19e8ff3c2d6e40a76d68a34060eb3. Nine original tests rerun locally before changes. Candidate hardening: external MCP credential scope; native deterministic compute; exact-plan authorization; separate receipt key; complete receipt comparison; durable step results; interruption reconciliation; failed sandbox status; fixed chronological context; model-independent Work UI. Candidate tests pending. Still required: independent verifier, full MCP interoperability, strict streamed body cap, edge quotas and rate limits, live provider credentials and acceptance, persistent isolated worker pool and recursive execution, mobile browser acceptance and deployment. Single-operator only. Sponsor claims require actual evidence.

First hardened commit b83fd5fa385b0c4b4dd0097c09f58a461184963f: GitHub Actions run 49007116389, job 150737231202: 15 tests passed and node syntax check succeeded. Browser navigation was blocked by the local environment; added browser CI gate. Graph candidate adds deterministic fan-out/fan-in, typed bounded dependencies and algebraic postconditions, not independent VM agents. Candidate must pass before promotion.

Graph commit 66892c07c7253b12bcf924eebf3ebb5208c39770: backend job 150737880568 (run 49007332110) reported 25 tests passed. Added bounded decimal parsing against exponent resource exhaustion, typed malformed-plan rejection, Ed25519 portable evidence and a separate mathematical graph recheck. Controller key must be pinned independently; other tool claims remain controller attestations. Candidate CI pending.

