# TMS adapter and verification gate

The [sandbox](https://d1koyi9gmfyw6w.cloudfront.net/) did not resolve during discovery. The [pilot pack](https://github.com/neeraj0786/aiopen-r2-datasets/releases/tag/dellivery-v1) and kickoff establish a 50-record feed, 30 requests per minute per API key, a PIN service, opt-out, and idempotency through the `Idempotency-Key` header. The brief gives `POST /v1/sandbox/tenants` for provisioning a disposable tenant. **The shipment routes and response fields below describe our simulator. They have not been verified against the hosted service.**

## Provisional wire format

Use `X-API-Key` for reads and writes. Pass the supplied tenant key for each request. The simulator indexes events by AWB and records effects independently per key.

| Operation | Simulated request | Expected response |
| --- | --- | --- |
| Feed | GET `/v1/ndr?limit=50&cursor=...` | `items` containing NDRs and nullable `next_cursor`. Omit the cursor on page one. |
| Shipment | GET `/v1/ndr/{awb}` | NDR record as in the pilot archive, optionally wrapped in `ndr`. |
| PIN | GET `/v1/pincodes/{pin}` | Boolean `serviceable`. The fake accepts six digits starting with 1–9 except 123456 and 999999. This rule has no geographic meaning. |
| Mutation | POST `/v1/shipments/{awb}/{action}` | JSON with `status=applied`, matching `action`, `receipt_id` and optional matching `awb`. |

The `reattempt` body contains `date` (ISO local calendar date) and `slot`. The `address_update` body contains `line1`, `landmark` and `pincode`. Send an empty object for `rto`, `prepaid` and `opt_out`. Never include a customer-facing payment link in logs. The TMS owns payment collection.

## Reliability and safety

- Pass one shared `Tms` instance per service and a persistent `quota_path` for restart-safe limits. Every request, retry and PIN check consumes the same rolling budget. Interactive requests take priority over a background poll waiting in the same process.
- Use four attempts at most for transport errors, 408, 429 or 5xx. Apply randomized exponential backoff and per-key cooldowns. A cooldown beyond 60 seconds returns a retryable error promptly and blocks new calls until the recorded deadline.
- Persist the operation key and body before dispatch. Retry the same bytes under the same key. A lost response, conflict, malformed receipt or server failure can leave the write ambiguous. Preserve that uncertainty across later rejections and never invent a second key. The adapter returns only a fingerprint of the receipt ID.
- Set `Simulator.drop_next = True` to drop a response **after** applying one write. In-memory simulator receipts survive application-client reconstruction only while the simulator instance lives. Keep simulation separate from the live client. No automatic fixture fallback exists.
- Run `python -m pytest -q tests/test_tms.py` to exercise paging, restart-safe budgets, error handling, concurrency and a lost response.

## Before enabling a live pilot

1. Confirm DNS and inspect `GET /`. Provision a fresh sandbox tenant and keep its key in local secret storage.
2. Check actual pagination, direct lookup, auth, body fields, PIN handling and status codes. Update `app/tms.py` via the `routes`, `auth_header` and `auth_prefix` arguments or adjust its wire mapping. Keep the public evaluator API unchanged.
3. Check opt-out scope, link behavior, RTO, courier cutoffs, allowed attempts and whether address/payment changes trigger a booking automatically.
4. Confirm idempotency retention, duplicate-response semantics and how to read back the shipment. In a disposable tenant, compare actual effects before and after dropping a successful response. Record redacted proof of one booking.
5. Measure cold-start lookup, 429 handling and synchronous evaluator timing before release. An unresolved conflict must remain visible for desk reconciliation.
