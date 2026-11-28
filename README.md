# Pact

### Keep the delivery promise. Show the work.

Pact is a delivery recovery desk for an operations manager. It joins two separate systems through **real Synapse-generated MCP servers**: Orders knows what the customer paid for and when it was promised; Fulfillment knows where the shipment is, what stock remains and which carrier can still make the deadline.

Built by **Sarthak Gupta** for **2nd Brain Labs × Geek Room Vibe-a-thon, Track 3: A Copilot Across Two Systems**.

**[Watch the 3:08 narrated demo](DEMO.md)** · **[Explore verified recorded runs](https://pact-delivery-copilot.sarthakgupta496399.chatgpt.site/)**

The demo uses edited captures of actual app states, fictional data and synthetic narration. The hosted viewer is read-only; the complete runnable local application is below.

**For judges:** follow the [three-minute review route](docs/JUDGE_GUIDE.md), then
inspect the [verification record](docs/VERIFICATION.md). The source includes
**98 actual integration MCP calls**, a separate **7-read ChatGPT-directed MCP
session**, and **13 passing focused tests**. These are operations on fictional
sample data; the public interface replays their captured states.

## The demonstration

1. Ask **“Which paid orders will miss their promise, and what value is at risk?”** Pact joins the order and shipment records and exposes the evidence behind each answer.
2. Ask **“Which can we rescue within a ₹600 additional shipping budget?”** Pact checks inventory, destination, route ETA and carrier cutoffs, then computes a recovery portfolio under the shared budget and stock constraints.
3. Review the exact changes. Approve the plan. Pact reserves stock, updates the order and commits the reservation. Mutations use signed capabilities, optimistic version checks and idempotency keys.
4. Exercise a partial failure. When the order write is known to have failed, the reserved stock is released. An uncertain write is inspected rather than blindly retried or rolled back.
5. Add a carrier-alert endpoint to the fulfillment app, rebuild using **`synapse build --discover`**, reconnect the generated MCP server and use the new tool. An outage changes the evidence and invalidates the earlier plan.

All customer, inventory, shipment and monetary examples are **fictional fixtures**. A recovery changes the sample applications' SQLite state; it does not book a real carrier, contact a customer or spend money.

## Quick start

Requires **Python 3.12+** and **Node.js 20+**. The checked-in generated MCP servers are real Synapse output. Rebuild them after cloning to produce local client paths and the accompanying provenance record. Python 3.12 is required by the generated code's f-string syntax.

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
npm install --prefix .tools --save-exact --legacy-peer-deps @2ndbrainlabs-ai/synapse-cli@0.1.9
.venv/bin/python scripts/generate-mcp.py
.venv/bin/python scripts/reset-discovery.py
.venv/bin/python scripts/dev.py
```

Open `http://127.0.0.1:8789` and use **Reset scenario** for fresh fictional records. The reset-discovery command restores the pre-update source so the live endpoint-addition demonstration can be repeated. The launcher starts both underlying services and the review app together. It creates a random local approval-signing secret when one is not supplied. Keep the stack together: the operator API and services need the same secret, while MCP child processes must not receive it.

The application uses a fixed, clearly labelled sample clock, **28 November 2026 at 18:00 IST**, so cutoffs and expected outcomes are reproducible when run later.

## What is actually running?

```mermaid
flowchart TD
    H["Operator review"] --> A["Pact planner and executor"]
    C["External MCP agent"] --> M1["Synapse Orders MCP"]
    C --> M2["Synapse Fulfillment MCP"]
    A --> M1
    A --> M2
    M1 --> O["Orders API and SQLite"]
    M2 --> F["Fulfillment API and SQLite"]
```

| Component | Implementation |
| --- | --- |
| Orders | Independent Python FastAPI sample app and SQLite database |
| Fulfillment | Independent Python FastAPI sample app and SQLite database |
| MCP layer | Official Synapse CLI 0.1.9, local Auto generation, MCP stdio transport |
| Decision calculation | Deterministic constraint checks and bounded portfolio optimization from live tool results |
| Review and execution | Local Python application with a durable approval ledger, signed scope, version checks and compensation |
| External agent | An MCP-compatible model/client can call the generated tools directly; the included session client records actual tool use |
| Public reviewer interface | Clearly labelled recorded-run viewer; it does not claim to run a live hosted LLM |

The guided review interface uses a deterministic policy planner. It does not silently call an AI model. Synapse's local Auto mode also performs deterministic route extraction and server generation; it does not need model inference.

The [separate external-agent session](evidence/external-agent-session.json)
records ChatGPT selecting **seven actual read-tool calls** and supplying three
answers from the returned data. It first joined orders and shipments, then
checked inventory and routes, and finally used the newly discovered carrier-alert
tool to withdraw its earlier recommendation. The session transport does not call
an internal model API. Its provenance describes the observed workflow; it is not
cryptographic proof of model identity.

## How this meets Track 3

| Track requirement or judging criterion | Where to verify it |
| --- | --- |
| Two separate codebases become two MCP servers | [`systems/orders/`](systems/orders/) and [`systems/fulfillment/`](systems/fulfillment/) each contain their own application, approval checks and actual generated server. |
| At least two questions require both systems | The late-paid-order question joins promises/payment with shipment ETAs; the budget question joins order value/destination/SKU with stock, route prices and cutoffs. Both appear in the [integration](evidence/verified-session.json) and [external-agent](evidence/external-agent-session.json) records. |
| Add an endpoint, rediscover and use it immediately | [`discover-carrier-alerts.py`](scripts/discover-carrier-alerts.py) adds the handler and invokes official `synapse build --discover`. The record shows the schema changing from 10 to 11 tools and the external agent calling `get_carrier_alerts`. |
| Combine the systems correctly | Initial risk is five paid orders worth **₹15,795**. The initial optimum covers **₹9,297** for **₹600**; after the carrier signal, the optimum covers **₹7,498** for **₹480**. These totals are computed from tool responses. |
| Realistic use case and a clean update | The operator balances a promised delivery against finite stock and additional shipping cost. New facts invalidate the old plan; exact approvals, guarded writes, compensation and readback make the change inspectable. |


## Why Synapse is central

The agent never treats a manually authored mock response as an MCP result. It initializes the generated servers, reads their actual `tools/list` schemas, calls those tools over MCP and checks the returned data and errors. The generated wrappers invoke the existing apps' HTTP endpoints.

The Orders and Fulfillment apps remain separate codebases and databases. Their business records are joined only in the agent. Endpoint additions become available by running the official discovery/build flow and reconnecting the same service boundary. Generated Python output is kept with its CLI version, source hash and generation logs.

The selected provider configuration is keyless `ollama` because the CLI validates a provider setting before local builds. **No Ollama model is invoked in deterministic Auto mode**, and no model-inference claim is made for generation. No Synapse signup or API key is required for this path.

## Approval and failure boundaries

- A plan identifies the exact orders, routes, costs and source versions used for review.
- A signing secret is held by the local operator API and sample services. MCP clients do not receive it.
- Service-side approval verification rejects a forged capability or changes outside its scope.
- Stock and order versions are checked transactionally so stale evidence cannot authorize a changed operation.
- Repeating an operation with the same idempotency key cannot create a second reservation or order update; reusing a key for different inputs is rejected.
- Compensation releases a known uncommitted reservation. An ambiguous post-write outcome requires inspection.

This is a **single-operator local developer prototype**, not a production multi-tenant authorization system. A trusted process on the same computer can operate the review API. Do not expose the writable local application publicly without adding user identity, access policy and operational controls.

## Evidence and verification

The `evidence/` directory retains actual Synapse generation provenance, MCP schemas and raw sanitized execution records. Evidence uses fictional data and redacts bearer approval capabilities and secrets. Expected fixture totals are documented in [the service contract](CONTRACT.md); they are checks to reproduce, not customer impact claims.

| Evidence | What actually ran |
| --- | --- |
| [Verified integration](evidence/verified-session.json) | **98 MCP calls** across the two real generated servers, including an intentionally rejected booking, verified stock release, live discovery, stale-plan rejection and final committed recoveries. |
| [External assistant session](evidence/external-agent-session.json) | **7 ChatGPT-directed read calls**, three recorded answers, an actual tools/list refresh and use of the added carrier-alert tool. No write was requested by that session. |
| [Focused tests](tests/test_agent.py) | **13 passing checks**, including shared stock, budget tradeoffs, cutoff handling, stale approvals, replay, redaction and contradictory readback. |

```bash
.venv/bin/python -m unittest discover -s tests -v
```

To inspect the systems through an external MCP-capable assistant, use the
generated client configuration described in [the Synapse guide](docs/SYNAPSE.md).
The included JSON-lines session can also be run while its two sample services
are alive:

```bash
.venv/bin/python scripts/serve-systems.py -- \
  .venv/bin/python -m agent.session
```

It prints observed tools/list schemas and accepts explicit tool selections;
it supplies no model reasoning of its own. Run this separately from the
workbench stack so both launchers do not compete for the service ports.

Review [product decisions and primary references](docs/PRODUCT_DECISIONS.md) for the choice of problem, judging criteria and scope. The complete API contract is in [CONTRACT.md](CONTRACT.md).

## Source map

| Directory | Purpose |
| --- | --- |
| `systems/orders/` | Orders application and its generated MCP server |
| `systems/fulfillment/` | Fulfillment application and its generated MCP server |
| `agent/` | MCP client, planner, approvals, executor and review API |
| `web/` | Operator interface and recorded-run viewer |
| `scripts/` | Service launcher, official Synapse generation and discovery |
| `tests/` | Constraint, approval, error and execution checks |
| `evidence/` | Sanitized generation and execution records |
| `docs/` | Product reasoning and submission documentation |

## Origin and license

This project was created on **28 November 2026** for this event using AI coding assistance. Its two sample applications are deliberately small fictional systems, as permitted by the participant guide. The application code is MIT-licensed. Synapse CLI is an external Apache-2.0 project; Python and npm dependencies retain their own licenses. Benchmark products are credited as research references, not bundled or represented as our work.
