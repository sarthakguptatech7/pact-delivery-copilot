# Real Synapse integration and reproduction

PACT uses the official **@2ndbrainlabs-ai/synapse-cli 0.1.9** to inspect two independent Python/FastAPI applications and create two real MCP servers. The CLI is Apache-2.0 licensed. Official references:

- [CLI source](https://github.com/2ndbrainlabs-ai/synapse-cli-ts)
- [Current documentation](https://2ndbrainlabs.ai/synapse/docs)
- [Pinned source examined for this build](https://github.com/2ndbrainlabs-ai/synapse-cli-ts/tree/26a4b1a99d3e6dd76dfbc72e17eabb9f0aaf002a)
- [Official local Auto implementation](https://github.com/2ndbrainlabs-ai/synapse-cli-ts/blob/26a4b1a99d3e6dd76dfbc72e17eabb9f0aaf002a/src/commands/v2/local-auto-flow.ts)
- [CLI license](https://github.com/2ndbrainlabs-ai/synapse-cli-ts/blob/26a4b1a99d3e6dd76dfbc72e17eabb9f0aaf002a/LICENSE)

## What actually runs

Each independent application owns a separate SQLite database. Its generated Python MCP process forwards calls to that application's HTTP API. PACT's operator agent discovers tools and calls them through the official Python MCP SDK over stdio. It joins actual tool responses to identify late paid orders, searches feasible recovery portfolios and coordinates reserve → order repair → reservation commit. A booking rejection triggers readback and safe release of still-reserved stock.

This demo uses fictional ecommerce records and a fixed scenario clock, **28 November 2026 at 18:00 IST**. INR totals describe those fixtures, not real customers or financial results. Local Auto generation is deterministic route extraction and code rendering; it does not invoke a language model. No model inference, model-generated reasoning, external delivery booking or real payment is claimed by this integration.

## Install and generate

Use Linux/macOS with **Node 20+ and Python 3.12+**. Python 3.12 is needed for the nested f-string syntax emitted by this CLI version. Docker and a Synapse account are unnecessary for this path.

```bash
python3.12 scripts/setup-local.py
```

The script creates `.venv`, installs the pinned Python requirements, installs the official CLI 0.1.9 under `.tools`, and runs `scripts/generate-mcp.py`. The npm command uses `--legacy-peer-deps` because the official package combines tree-sitter 0.25 with several non-Python grammar packages declaring older peer ranges. The Python grammar and runtime used here both support 0.25; real extraction and protocol calls were verified.

For a manual generation inside either Python codebase:

```bash
../../.tools/node_modules/.bin/synapse build \
  --local --provider ollama --auto \
  --endpoints 'GET /orders,GET /orders/{order_id},POST /orders/{order_id}/repair' \
  --base-url http://127.0.0.1:8011 --server-name pact-orders
```

The CLI validates a provider configuration before dispatching Auto mode. The supported keyless Ollama configuration satisfies that validation; **no Ollama server or model is started or called**. Do not add `--smart-names`: that optional feature does use inference. Hosted generation and Custom composition are separate paths with their own credential or model requirements.

`scripts/generate-mcp.py` selects explicit endpoints, excludes fixture-reset and health routes, captures CLI logs and source/output hashes, and copies the newest generated file byte-for-byte to the stable `synapse_auto_server.py` name. It removes only redundant numbered generation outputs. The generated source is not hand-edited. The portable runtime manifest is written to `services/mcp_manifest.json`; the bridge resolves paths against the repository and uses `.venv/bin/python` when available.

## Run and verify the actual protocol

```bash
.venv/bin/python scripts/serve-systems.py -- \
  .venv/bin/python scripts/smoke-mcp.py
```

The launcher starts orders on 127.0.0.1:8011 and fulfillment on 127.0.0.1:8012, then runs the supplied command with both services alive. When that command finishes, it stops the services. Without a child command it keeps the services running until interrupted. The project's main development command wraps the operator API and interface in this same process tree.

The protocol smoke test initializes both actual generated servers, obtains `tools/list`, calls six read tools, checks all eight orders are present, and verifies an unsigned repair is rejected without changing the order. Evidence is saved as `evidence/mcp-smoke.json` and `evidence/mcp-tools.json`. Generation evidence records CLI version, exact selected routes and SHA256 hashes. These are real local runs over seeded data.

## Repeat the required live endpoint update

Start from the baseline, with no carrier-alert tool. In the running demo, discovery executes:

```bash
.venv/bin/python scripts/discover-carrier-alerts.py
```

That script adds an actual `GET /carrier-alerts` handler to the fulfillment application, enables a fictional Jetline hub outage, and invokes the real CLI with **`synapse build --discover`**. Uvicorn reloads the changed application. The operator bridge then closes and reconnects the fulfillment MCP process, lists the new tool and calls it. The carrier alert invalidates the previous cheapest route and changes the computed portfolio.

To reproduce the demonstration from its initial state:

```bash
.venv/bin/python scripts/reset-discovery.py
```

Reset restores the exact saved pre-discovery source, refuses to overwrite unrelated source edits, and reruns real discovery. It writes separate reset evidence so the successful live-update log/hash remain available. Reconnect the fulfillment MCP client after this operation, and reset the fictional data through the interface if previous bookings should also be cleared. Source reset and data reset are separate operations.

## Approval and failure boundary

The operator signs the exact approved order/route/version/cost portfolio with a short-lived HMAC capability. Both services validate that capability. The secret is generated for the local stack or supplied as `PACT_APPROVAL_SECRET`; it is excluded from MCP child environments. Tokens remain internal and are redacted from UI/evidence traces.

SQLite transactions protect resource reservations and version comparisons. Exact retries replay the original stored result; changed requests under an existing key fail. Duplicate approval/order reservations fail. A failed booking can release only its own still-reserved stock. A committed reservation cannot be released, and ambiguous failures require inspection rather than an unsafe automatic retry.

These are trusted local sample services. Their fixture-reset routes are excluded from the generated MCP tool selection and are intended for the local demonstration. A public guided replay, if supplied, is separately labelled and does not imply these Python services run inside a Worker.
