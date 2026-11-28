# PACT narrated demonstration

Target: approximately three minutes; 1920×1080 MP4.

Disclosure: edited walkthrough assembled from captured application states, with fictional fixtures and a synthetic English voice. Actual local Synapse generation, MCP tool execution, and recorded external-agent reads are the evidence. This is not presented as continuous screen recording or a hosted live language model.

## 1. THE BUSINESS PROBLEM

Frame: `01-overview.jpg`

PACT is a delivery promise recovery desk for operations teams. The question is practical: which paid orders will arrive late, and which promises can we still save? This edited walkthrough uses captured application states, fictional orders, and a synthetic voice. The two-system Synapse integration and recorded tool calls are real.

## 2. QUESTION ONE · FIND THE RISK

Frame: `02-evidence.jpg`

First, PACT joins order payments, values, and promised dates with shipment estimates from a separate fulfillment system. Five paid orders are late, putting fifteen thousand, seven hundred ninety-five rupees at risk. Unpaid and on-time orders are excluded, and every row keeps its source.

## 3. QUESTION TWO · FIND THE RECOVERY

Frame: `03-plan.jpg`

Next: what can we rescue with six hundred rupees? The planner checks warehouse stock, delivery dates, carrier cutoffs, and route prices. It evaluates combinations to find the strongest portfolio. The initial best choice saves three orders worth nine thousand, two hundred ninety-seven rupees, using exactly six hundred.

## 4. EXACT-PLAN REVIEW

Frame: `04-approval-execution.jpg`

Execution begins with a human review of the exact plan. A signed, short-lived approval binds its orders, routes, budget, and versions. The workflow reserves stock, updates the order, then commits the reservation through the generated M C P tools. Duplicate actions and stale approvals are rejected.

## 5. A FAILURE WE CAN ACCOUNT FOR

Frame: `05-compensation.jpg`

Failure is part of the demonstration. An injected booking rejection occurs after stock is reserved. PACT checks the order again, then releases the unused reservation. The audit records the booking as failed and the unused stock as released, preserving a clear account of what actually happened.

## 6. SYNAPSE AT THE CORE

Frame: `06-tools-before.jpg`

Synapse provides the integration. The official command-line tool scans two independent Python codebases and generates two M C P servers. Their original catalog contains ten tools. Local Auto generation uses deterministic route extraction and code rendering, with no language model call inside the generator.

## 7. THE REQUIRED LIVE UPDATE

Frame: `07-discovery.jpg`

Now the system changes. We add a real carrier alerts endpoint, run Synapse build with discover, and reconnect the fulfillment server. The catalog grows to eleven tools. Calling the new tool reveals a fictional Jetline hub outage, blocking two routes that the earlier plan depended on.

## 8. RECOMPUTE FROM THE NEW EVIDENCE

Frame: `08-replan.jpg`

With that new evidence, PACT replans. The best feasible choice is now two orders worth seven thousand, four hundred ninety-eight rupees, for four hundred eighty rupees. The previous approval cannot authorize this changed plan. Fresh review keeps the decision aligned with the latest evidence.

## 9. VIBE-A-THON · TRACK THREE

Frame: `09-agent-evidence.jpg`

The repository includes a ninety-eight-call integration record and a separate external ChatGPT-directed session with seven real M C P reads. The interface uses a deterministic planner; the external assistant supplied its own tool choices and conclusions. These records preserve the findings, failures, and recovery. PACT turns disconnected systems into reviewable action.
