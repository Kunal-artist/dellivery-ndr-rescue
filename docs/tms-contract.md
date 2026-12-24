# Dellivery TMS sandbox

The application uses the [replacement sandbox](https://d2fx6o52qv8n2b.cloudfront.net/). We tested from the local FastAPI evaluator on 21 and 22 December 2026 with a disposable tenant and synthetic shipments. The hostname in the original brief did not resolve during the December 24 check. The replacement served the matching API over HTTPS. Verify the origin with the organizer before using a judging key.

## Verified requests

Provision a test tenant with `POST /v1/sandbox/tenants` and a JSON `name`. Pass the resulting key as `Authorization: Bearer <key>`. Keep it out of source control, logs and chat. The desk uses its configured tenant or the simulator. Evaluation always uses the key supplied with that conversation.

| Operation | Request | Expected result |
| --- | --- | --- |
| Feed | GET `/v1/ndr?status=open&page=1&per_page=50` | `data` plus integer `next_page` or null |
| Lookup | GET `/v1/ndr?awb={awb}` | One matching NDR in `data` |
| Read-back | GET `/v1/shipments/{awb}` | Matching shipment with `timeline` |
| PIN | GET `/v1/pincodes/{pin}` | Boolean `serviceable`, with local format validation first |

Each write is a POST under `/v1/shipments/{awb}/` with an `Idempotency-Key`. Check the returned AWB and action-specific state before acknowledging success.

| Suffix | JSON fields | Verified evidence |
| --- | --- | --- |
| `reattempt` | `date`, `slot`, `note` | `REATTEMPT_SCHEDULED` and matching `next_attempt` |
| `address` | `line1`, `landmark`, `pincode`, `city` | Exact updated address |
| `payment-mode` | `mode` set to `prepaid` | `PREPAID_PENDING` and a payment link |
| `rto` | `reason` | `RTO_CONFIRMED` |
| `opt-out` | Empty object | `opted_out` is true |

Delivery dates run from today through three days ahead in India, excluding Sundays. Slots are morning, afternoon or evening. Same-day cutoffs are local policy. Address correction retains the shipment city. Cross-city redirection needs operator review. Neither an address update nor a payment-link request proves a new booking, payment or delivery.

## Failure handling

A persistent rolling budget allows 30 requests per minute per key, including retries and PIN checks. Interactive traffic takes priority over polling. The client uses up to four attempts per cycle for transport errors, empty or truncated success responses, 408, 429 and 5xx, with jitter and per-key Retry-After cooldowns. The workflow stores the operation and body before dispatch. It reuses the same key across retries and restarts. Ambiguous outcomes block conflicting writes and eventually require operator review. The displayed reference is a fingerprint of the operation key because the sandbox supplies no separate receipt ID. Verify uncertain effects against the shipment timeline. The sandbox's idempotency retention period remains unknown.

## Reproduce the live check

With a disposable sandbox key supplied privately as `SMOKE_KEY`, run `python -m scripts.verify_sandbox --live`. This creates synthetic NDRs and changes them. It starts a temporary Uvicorn service bound to loopback, checks operator authentication, keeps Gemini disabled and tests both evaluator endpoints over HTTP against the remote TMS. Use `python -m pytest -q tests/test_tms.py` for an offline transport check.

For an independent deployment test, set `RESCUE_URL` to your trusted HTTPS service origin, `EXPECTED_REVISION` to its full Git commit and `SMOKE_KEY` to a **fresh disposable** sandbox key. Run `python -m scripts.verify_sandbox --live --hosted`. The verifier checks the deployment and auth boundaries before sending the key. It creates six synthetic shipments, submits multilingual confirmations to both public hooks, repeats approvals and checks the TMS directly. Allow a minute between groups for the shared sandbox request limit. The hosted check can use the service’s normal model budget. It exercises duplicate customer messages. Only the loopback test forces the lost TMS response.

The live run verified two distinct feed pages and read back exactly one event for each of `REATTEMPT_SCHEDULED`, `PAYMENT_LINK_SENT`, `ADDRESS_UPDATED`, `RTO_CONFIRMED` and `CUSTOMER_OPTED_OUT`. On 22 December the service verified absence of a booking before approval and replayed each final message. Each replay returned an empty reply list. The transport deliberately dropped the first successful booking response. The retry produced one matching booking. After STOP, another customer message received no reply.

A separate live Gemini check asked “Could the rider swing by tomorrow after work?” on a fresh test shipment. The evaluator proposed the correct date and evening slot. Independent read-back showed zero booking events before “yes” and one matching event after confirmation and response loss. These checks establish integration behavior for those examples only.
