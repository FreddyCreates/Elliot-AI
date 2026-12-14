# Elliot AI: Agent Studio & Tool API

## Submission copy

**Title:** Elliot AI: Agent Studio & Tool API

**Short description:** Elliot turns operational data into approved, replayable agent workflows. Use its Studio, Python tools, HTTP API and MCP server to inspect results and export signed evidence.

**Long description:**

Teams need to understand what an agent actually executed, which inputs it used, and whether the result survives a browser refresh or an interrupted run. Elliot AI makes that work visible in a single operator Studio and a reusable Python toolkit.

Create a mission from six practical recipes: budget variance, latency SLO checks, model benchmark comparison, sales trend, quality control, and campaign lift. Review the exact inputs and tool graph, approve its fingerprint, then run it through the persistent runtime. Each step records structured tool inputs and results in SQLite. Interrupted work can recover through an explicit resume flow. Export a signed proof and independently replay the deterministic calculations.

Developers can use the same capabilities through the HTTP API or connect another agent to Elliot's MCP server. The toolkit provides descriptive statistics, threshold checks, sample percentiles, trend fitting, scalar comparison and SHA-256 fingerprints. The model adapter supports configured Hugging Face inference or an operator-selected local OpenAI-compatible endpoint. Model calls stay within approved tools and bounded execution limits.

Elliot targets developers and operations teams who want a small, inspectable agent runtime they can run themselves. The competition demonstration uses real local Python execution, durable workflow state and proof export. A real local Qwen3-0.6B run selected Elliot’s tool, used its Python result and returned the correct mean, with a verified signed export. Hosted Hugging Face inference remains contract tested.

## Suggested form choices

- Primary track: **Tools & Toolkits for AI Agents**.
- Secondary track, if the actual form permits it: **Specialized AI Agents**, using the operational data analyst workflow.
- Optional special track, if the form permits it: **Human+Tech Week**. Elliot’s approval of the exact mission, execution trace and portable proof support meaningful human oversight and transparency. Eligibility and selection remain subject to the event form.
- Technologies actually used: Python, FastAPI, SQLite, MCP, REST API, Hugging Face inference adapter, JavaScript.
- Categories: developer tools, AI agents, data analysis, workflow automation.
- GitHub source: https://github.com/FreddyCreates/Elliot-AI/tree/feat/elliot-agent-stack48
- Review history: https://github.com/FreddyCreates/Elliot-AI/pull/2
- Cover: `docs/assets/elliot-launch.png` (generated brand illustration).
- Slide presentation: `docs/elliot-pitch.pdf`.
- Recorded demo: `docs/assets/elliot-demo.mp4` (3:30, captioned, no audio; actual UI plus presentation).
- Working application: https://elliot-ai-wine.vercel.app — browser-local open-weight chat and public deterministic Python tools; live inference and MCP/graph verified. See [hosted acceptance](HOSTED-VALIDATION.md). The full signed-proof Studio is self-hosted.
- Uploaded video URL: use the actual uploaded recording URL if required by the form.

## Commercial story

The initial customer is a developer or small operations team integrating model-assisted analysis into an existing application. Elliot reduces the custom work needed to connect a tool catalog, approval flow, durable execution and portable evidence. An initial business model could combine a free self-hosted toolkit with paid managed hosting, team administration and support. Those paid services are a product direction, not a launched offer or a claim of existing revenue.

## Submission status discipline

Code completion, a successful merge and a submission receipt are separate outcomes. Mark the competition entry submitted only after the authenticated form returns a saved or submitted receipt. Keep provider capability separate from live provider certification. Do not claim the signed export proves the truth of model prose or represents a hardware attestation.
