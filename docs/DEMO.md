# PACT demo walkthrough

[Watch the 3:08 narrated PACT demo](https://github.com/user-attachments/assets/a40ff082-bd7f-41e0-a3e2-0c9a81f89d64)

<!-- Publisher: insert the verified public video URL here. -->

**PACT — Delivery Promise Recovery** is a **3:08** narrated walkthrough for Vibe-a-thon Track 3: a copilot working across two systems.

The final file, `PACT_Delivery_Copilot_Demo.mp4`, is **1920 × 1080 at 24 fps**, with H.264 video, AAC audio and 35 timed captions. Its exact size is **4,316,417 bytes** (4.32 MB).

## Chapters

Times are rounded down to whole seconds from the final render metadata.

| Start | Chapter | What it shows |
|---|---|---|
| 00:00 | The delivery promise problem | One recovery desk across Orders and Fulfillment. |
| 00:22 | Which paid orders will arrive late? | Five paid orders and ₹15,795 in fictional order value at risk, joined across both systems. |
| 00:41 | What can we rescue for ₹600? | The initial three-order portfolio: ₹600 cost and ₹9,297 in order value. |
| 01:03 | Review and execute | Exact-plan approval, then reserve → repair → commit through generated MCP tools. |
| 01:24 | Contain a booking failure | An injected booking rejection, order readback and compensating stock release. |
| 01:43 | Synapse at the core | Two independent codebases, two generated MCP servers and ten original tools. |
| 02:04 | Add and discover a capability | Actual `/carrier-alerts` source addition, `synapse build --discover`, eleven tools and a fictional hub outage. |
| 02:23 | Replan with new evidence | Two orders in the revised plan: ₹480 cost and ₹7,498 in order value; fresh approval required. |
| 02:42 | Inspect the evidence | The 98-call integration record and separate external assistant session with seven actual MCP reads. |

## Format and provenance

This is an **edited walkthrough assembled from actual application captures**, arranged to explain the workflow. It is not a continuous screen recording. The captures show real local Synapse/MCP operations over **fictional ecommerce fixtures**. The English narration uses a **synthetic Neerja voice**; this is disclosed in the opening and throughout the video.

The application uses a deterministic policy planner, and Synapse Local Auto uses deterministic generation. A separate recorded external assistant session supplied its own tool choices and conclusions. The video does not claim that the hosted interface invokes a live language model, that a customer shipment was booked, or that the fictional order values are realized business results.

See the [narration script](DEMO_SCRIPT.md), [verified integration record](../evidence/verified-session.json) and [external agent session](../evidence/external-agent-session.json). Encoded frames were visually inspected, the complete MP4 decoded without errors, and narration levels and caption timing were checked.

## File integrity

SHA-256 of the final, unchanged MP4:

```text
4b103b6d2f7fbb23a12da1ed4cffb19663d194359c995885d65dbf57ada01cd6
```
