# PACT service contract

Two independent fictional sample applications. Values are integer INR. Scenario clock is frozen at **2026-11-28T18:00:00+05:30**, not the wall clock. Each service owns a separate SQLite database. Local internal URLs: orders `http://127.0.0.1:8011`, fulfillment `http://127.0.0.1:8012`.

## Read tools

All responses are dictionaries. GET routes have no query parameters. Date strings include their UTC offset.

- `GET /orders` → `{as_of, currency:"INR", orders:[{order_id,customer_name,city,sku,quantity,value_inr,payment_status,promised_at,status,version,recovery:null|{reservation_id,route_id,approval_id}}]}`.
- `GET /orders/{order_id}` → `{order: <same>}`.
- `GET /shipments` → `{as_of,shipments:[{shipment_id,order_id,carrier_id,estimated_delivery,status,version}]}`.
- `GET /inventory` → `{as_of,inventory:[{warehouse_id,sku,available,version}]}`.
- `GET /routes` → `{as_of,routes:[{route_id,carrier_id,carrier_name,hub_id,warehouse_id,destination,price_inr,estimated_delivery,cutoff_at,active,version}]}`.
- Dynamic `GET /carrier-alerts` → `{as_of,alerts:[{alert_id,carrier_id,hub_id,affected_route_ids,severity:"blocked",reason,active,version}]}`. This endpoint is absent initially. A live-discovery script adds its source, runs official `synapse build --discover`, and refreshes the MCP server.

Paid, unrecovered orders whose shipment ETA is after promised_at are at risk. Fixture expected result: O-1001…O-1005, **₹15,795**. O-1006 and O-1008 are on time; O-1007 is unpaid.

## Recovery write tools — internal services only

The agent/API owns human approval, approval hashes, budget limits and compensation. All writes require approval_id, **approval_token**, and idempotency_key. Both services independently verify an operator-issued HMAC capability before changing data. Reuse of an idempotency key with a different payload returns HTTP409. Success bodies include `replayed:true` for an exact replay. All version comparisons are transactional. Errors return `{detail:{code,message}}`.

1. `POST /reservations`
   Body `{order_id,route_id,sku,quantity,expected_inventory_version,expected_route_version,approval_id,approval_token,idempotency_key}`.
   Result `{reservation:{reservation_id,order_id,route_id,warehouse_id,sku,quantity,cost_inr,status:"reserved",version:1,approval_id},inventory:{warehouse_id,sku,available,version}}`.
   Checks active route, cutoff, active carrier alerts, route version, inventory version and available quantity. Atomically reserves stock.
2. `POST /orders/{order_id}/repair`
   Body `{expected_version,reservation_id,route_id,approval_id,approval_token,idempotency_key}`.
   Result `{order:<updated order>}`. Requires paid, unmodified, unrecovered order and version match; sets status `recovery_booked`, increments version, records recovery.
3. `POST /reservations/{reservation_id}/commit`
   Body `{expected_version,approval_id,approval_token,idempotency_key}`.
   Result `{reservation:<updated>}`. Reserved→committed, increments version. Call after order repair succeeds.
4. `POST /reservations/{reservation_id}/release`
   Body `{expected_version,approval_id,approval_token,idempotency_key}`.
   Result `{reservation:<updated>,inventory:<updated>}`. Reserved→released restores stock and increments versions. Use to compensate a failed order repair. Committed reservations cannot be released.

An ambiguous failure after order repair requires inspection; never blindly release or retry with a new key. Approval_id must match the original reservation for commit/release. Each tool result must be checked for MCP isError and HTTP errors.

The token format is `base64url(JSON claims).base64url(HMAC-SHA256(PACT_APPROVAL_SECRET, encodedClaims))`, without base64 padding. Claims: `{v:1,approval_id,expires_at:<epoch seconds>,plan_hash,budget_inr,total_cost_inr,orders:[{order_id,route_id,sku,quantity,expected_order_version,expected_inventory_version,expected_route_version,price_inr}]}`. Only the operator API and internal services receive the signing secret. MCP child processes receive the signed capability but cannot mint one. Services verify exact scope, versions, price, budget and expiry. Release alone permits an expired but correctly signed capability for its own still-reserved stock, so cleanup remains possible. A reservation is unique per approval/order; a changed idempotency key cannot reserve the same approval twice.

## Fixture routes and planning

Route costs/cities: R-01 Swift/BLR→Bengaluru ₹180; R-02 Jetline/MUM→Mumbai ₹220; R-03 Swift/DEL→Delhi ₹160; R-04 Jetline/MUM→Pune ₹140; R-05 Swift/BLR→Hyderabad ₹300; R-06 Steady/MUM→Pune ₹260; R-07 Steady/MUM→Mumbai ₹320; R-08 Budget/BLR→Hyderabad ₹120 with already-passed 17:00 cutoff; R-09 Swift/BLR→Chennai ₹180.

Objective: maximize rescued order value within ₹600, then rescued order count, then lower cost. Respect SKU stock, city, deadline, cutoff, active routes and discovered carrier alerts. Initial optimum: O-1003 + O-1004 + O-1005, cost ₹600, rescued value ₹9,297. Added MUM-HUB outage blocks R-02/R-04; refreshed optimum O-1001 + O-1005, cost ₹480, rescued value ₹7,498. Planning must compute these from tool responses, not hard-code them.

## MCP generation and invocation

Pin `@2ndbrainlabs-ai/synapse-cli@0.1.9`. In each Python codebase run `synapse build --local --provider ollama --auto --endpoints <explicit selection> --base-url <service URL> --server-name pact-orders|pact-fulfillment`. Auto uses deterministic route extraction/rendering and makes no model call. The keyless provider selection satisfies the CLI's configuration validation; no model inference is claimed. Do not add `--smart-names`.

Each generated `synapse_auto_server.py` is started with the project virtualenv Python and `ENDPOINT_BASE_URL` set to its service URL. MCP stdio, tools/list, tools/call; actual generated tool names will be exported in `evidence/mcp-tools.json` after generation. Use service-prefixed tool identities in the agent.

Admin fixture reset (excluded from generated MCP tool selection): `POST /demo/reset`, body `{confirmation:"RESET_FICTIONAL_FIXTURES"}`. This re-seeds only the service's fictional local database. Fulfillment reset preserves whether the dynamic endpoint is installed; discovery state belongs to source, not a database reset.

Ownership: service APIs, generated MCPs and service launcher — architecture agent; agent/API/approval ledger/tests — requirements agent; frontend — UI agent; root — build/hosting/publication.
