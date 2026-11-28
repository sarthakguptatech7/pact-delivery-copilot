# Why Pact is built this way

Pact is a delivery recovery desk for an operations manager at a small commerce business. It turns two separate sources of truth into an inspectable decision: the orders system knows what was promised and paid for; the fulfillment system knows shipment estimates, stock, routes and carrier disruptions.

## The brief determines the product

The official Vibe-a-thon participant guide describes Synapse as a way to make existing software usable by agents without rewriting it. Track 3 requires two separate codebases, two generated MCP servers, two questions that need both systems, and a newly added endpoint discovered with `synapse build --discover`. Its stated criteria are correct combination of both systems, realistic usefulness and clean updates. Small sample applications are explicitly allowed.

This makes the central design decision straightforward: demonstrate a useful cross-system decision, then show the decision change when the system learns a new capability. The interface supports that demonstration; it is not evidence of integration by itself.

## References and what we learned

**Pango, listed by Y Combinator:** commerce operations often span several tools, and delivery/return work is a practical target for agents. This supports choosing a specific post-purchase workflow. Pact does not reproduce Pango's product, claim its customers or use its reported results.

**Lark, listed by Y Combinator:** inventory and operational decisions benefit from working with existing business systems and explicit approval limits. Pact takes the narrower delivery-recovery problem and makes the constraint calculation and evidence visible.

**Solo.io's 2026 MCP and AI Agents winners:** the organizer highlighted practical remediation, multi-system integration, useful demos and enforced controls in several winning entries. That suggests demonstrating completed work and a recoverable failure is more persuasive than presenting a broad collection of agent features. This is a product judgment, not a prediction of this event's results.

**Inngest's replay guidance:** rerunning an operation requires knowing which side effects already happened. Pact therefore gives mutations stable idempotency keys and treats an ambiguous post-write failure differently from a verified pre-write failure.

## The two judge-facing questions

1. **Which paid orders will miss their delivery promise, and what order value is exposed?** Payment and promise information comes from Orders. The estimated arrival comes from Fulfillment. The answer must show its join on `order_id`, exclude unpaid and already-recovered orders, and retain the source records.
2. **Which of those orders can we rescue within a ₹600 additional shipping budget?** The answer also needs warehouse stock, destination, carrier cutoff, route ETA and price. A bounded optimizer selects the highest total order value, then the most orders, then lower cost. The model does not invent inventory or do unverified monetary arithmetic.

## The distinctive moment

A carrier-alert endpoint is absent from the first tool registry. During the demonstration, a script adds that endpoint to the fulfillment codebase, runs the official Synapse discovery/build command, and reconnects the generated MCP server. The new response exposes a hub outage. Pact invalidates the old review and recomputes its options using the additional evidence.

The point is not that a UI can display an outage. The point is that the agent can use a capability it did not previously have, while the sources of truth remain separate applications.

## Recovery as a complete workflow

An approved plan reserves warehouse stock, records the revised delivery arrangement in the order system, and commits the reservation. A known failure before the order update releases the reservation. An uncertain outcome after the order write requires inspection rather than blind replay or destructive compensation. Version checks detect data that changed since review. Service-verified approval capabilities bind the authorized changes to the reviewed scope.

The project uses fictional customers, inventory and shipments. Changes are real writes to the sample services' independent SQLite databases. No carrier booking, customer contact, payment or business impact is claimed.

## Deliberate scope

The included local application performs real MCP calls against Synapse-generated Python servers. A public recorded-run viewer may display the captured evidence for reviewers without provisioning an LLM or exposing a writable business service. That viewer must clearly identify itself. External model use and deterministic planning must be distinguished in the demo and documentation.

The prototype is a single-operator developer demonstration. Production deployment would additionally require organization identity, role policies, secret management, service availability controls, operational monitoring and durable distributed execution. Those are not represented as finished features.

## Primary sources

- Official participant guide: https://drive.google.com/file/d/1k_A_9cFr7WL9qyG6NAxbBJyp1goZS8l6/view
- Event: https://luma.com/k1fova8c
- Synapse documentation: https://2ndbrainlabs.ai/synapse/docs
- Synapse CLI source: https://github.com/2ndbrainlabs-ai/synapse-cli-ts
- Pango: https://www.ycombinator.com/companies/pango
- Lark: https://www.ycombinator.com/companies/lark-2
- MCP hackathon winners: https://www.solo.io/blog/celebrating-the-winners-of-the-2026-hackathon-for-mcp-ai-agents
- Recovery and idempotency: https://www.inngest.com/docs/platform-and-operations/rerun-a-run
