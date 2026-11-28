# PACT: a three-minute review

**Track 3 — A Copilot Across Two Systems**

PACT helps a delivery operations manager find paid orders likely to miss their
promise and choose a recovery within a shared shipping budget. Orders and
Fulfillment are separate Python applications and SQLite databases. Synapse turns
each into an actual MCP server; the agent joins their returned evidence.

[Open the public recorded viewer](https://pact-delivery-copilot.sarthakgupta496399.chatgpt.site).
The review interface is a clearly labelled **recorded run**. Its controls
open captured states; approval and execution are disabled there. The same
interface operates against the running systems when started locally using the
[README quick start](../README.md#quick-start).

## Review route

| Time | Open or inspect | What to look for |
| --- | --- | --- |
| 0:00–0:30 | **At-risk promises** | Five paid orders, **₹15,795** of fictional order value. The evidence joins payment/promise fields from Orders with shipment ETAs from Fulfillment. Unpaid and on-time orders are excluded. |
| 0:30–1:00 | **Reviewed plan** and the budget question | Three proposed recoveries cost **₹600** and cover **₹9,297**. Inspect the selected routes, stock constraints, exact changes and plan fingerprint. The cheapest route alone is not the objective. |
| 1:00–1:30 | **Failure contained** | The recorded run made a real reservation, deliberately triggered a rejected booking, read back the order and released the reservation. Stock counts and order state were verified; inventory versions still advance. |
| 1:30–2:00 | **Carrier discovery** → **Tool registry** | An actual endpoint was added and rebuilt with official `synapse build --discover`. The generated registry gained `get_carrier_alerts`; the old plan became stale. The refreshed portfolio costs **₹480** and covers **₹7,498**. |
| 2:00–2:30 | **Recovery completed** | **O-1001 and O-1005** were reserved, booked and committed through the generated MCP tools. Inspect the audit and readback rather than relying on a success badge. |
| 2:30–3:00 | **Evidence** → **External agent verification** | A separate ChatGPT-directed session contains **seven real read-tool calls and three answers**. The assistant uses the newly discovered tool and withdraws its initial recommendation after the carrier outage appears. |

## Evidence to open directly

- [Verified integration: 98 actual MCP calls](../evidence/verified-session.json)
- [External assistant: seven directed reads and three answers](../evidence/external-agent-session.json)
- [Initial observed MCP schemas](../evidence/mcp-tools.json)
- [Actual Synapse discovery record](../evidence/synapse-fulfillment-discover.json)
- [Verification details and 13 passing checks](VERIFICATION.md)
- [Reproduce the generation and endpoint update](SYNAPSE.md)

## What the demonstration proves

Both required questions combine the two independent systems. The live update is
a real source change, official Synapse regeneration, client reconnection and use
of the new tool. The operational decision changes because new carrier evidence
changes which routes are feasible. Signed approvals bind exact orders, costs and
versions; transactional guards and compensation make writes inspectable.

The public record includes both deterministic planning and an external model
session. They have distinct roles: the guided planner computes the constrained
portfolio; ChatGPT selects generated MCP reads and reasons from their results.
Synapse Local Auto generation itself is deterministic and invokes no model.

## Limits to keep in view

The people, orders, inventory, outage and INR amounts are fictional sample data.
No real shipment, customer contact or payment occurs. The failure drill is
deliberately injected. The public site replays a completed run; live writable
operation is a local, single-operator prototype. The two databases do not share a
distributed transaction, so a later failure can leave earlier portfolio items
committed. Ambiguous writes require inspection. The session's model provenance
is descriptive, not cryptographic identity attestation, and no measured business
impact is claimed.
