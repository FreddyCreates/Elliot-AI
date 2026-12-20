# Mobile runtime release acceptance

The browser workspace uses an exclusive native Web Lock when available. A warm lightweight model may retain the lock for up to 30 seconds; concurrent requests must reject, and a release during active inference must wait for completion. Native browser locks coordinate a local origin, not other devices. Browsers without Web Locks serialize chat within a single tab but disable the multi-agent batch path; cross-tab safety cannot be guaranteed there.

## Tests

- `node tests/mobile_residency.cjs`: fixture-based overlap, deferred release, warm reuse, cross-tab lock denial, marker ownership and interruption recovery.
- `python tests/mobile_browser_locks.py`: actual Chromium Web Locks using mobile viewport and two tabs, no model weights required. This is not an iOS device certification.
- `node tests/model_cache.cjs`: canonical URL cache, revision isolation and strict no-network cache misses.
- `python tests/offline_model_smoke.py`: actual cold-worker offline generation, Hub and full shell checks.

## Physical iPhone/iPad acceptance (Safari, then home-screen PWA)

1. Open the production domain and create a small conversation and a Vault note. Select and load SmolLM2 135M. Wait until load succeeds; verify a nonempty answer to a fresh unrelated question.
2. Submit a second question immediately; the warm session must still answer. Start a longer generation then stop it; no duplicate completion may appear.
3. Background Elliot while generating, return, and start a new prompt. Resume must not start a second worker or silently replay the previous prompt.
4. Open Elliot in two Safari tabs; while one is generating, request generation from the other. The second must be denied, then succeed after release. Close tabs and reopen the workspace; conversation, notes and model selection must remain.
5. Load Qwen2.5 0.5B if device capacity permits. Interrupt a generation by force closing the tab. Reopen: a lightweight session should be selected if the interruption marker survived, without deleting the prior preference or weights. Explicitly reselect the prior model to resume it. A browser may evict caches under memory/storage pressure; previous-load history is a hint, not proof of local availability.
6. After the app shell is controlled, enable airplane mode and use Model Studio's cache-only probe after reload. It must generate nonempty output with network disabled, or present a real cache/runtime error without erasing data.
7. If the shell cannot reopen, navigate to `/recover.html` on the same origin. Recovery may select the light model and reset app-shell caches; it must not clear model-runtime cache, workspace storage, or downloaded documents.

Record device model, iOS version, Safari/PWA, selected model, browser storage estimate, step outcomes, error strings and whether the application resets. Do not label the physical-device gate passed until the actual device run is recorded.

The cache-only probe uses the same Hub URL resolver as an online load with a strict fetch hook, rather than switching to a different `/models/` local lookup path. It records hits, writes, network requests and cache errors; the offline test is distinct from complete airplane-mode operation.

Model artifacts are persisted before inference begins; the runtime never clones/tees a large weight response into a second concurrent buffer. If persistence fails, report it instead of silently repeating the download.
