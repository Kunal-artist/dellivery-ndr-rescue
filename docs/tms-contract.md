# Dellivery TMS sandbox

The [sandbox used for verification](https://d2fx6o52qv8n2b.cloudfront.net/) implements the API below. The original brief named `d1koyi9gmfyw6w.cloudfront.net`, which did not resolve in our December 24 check. The verifier uses the fixed origin in [app/tms.py](../app/tms.py). Reading a new tenant's writes back from that origin checks compatibility with the deployed evaluator. Only the organizer can confirm which origin will issue judging keys.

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

The public inbox is a simulator. To test real sandbox writes, install the [Python dependencies](../README.md#quick-start) and run from the repository root. Check out the revision shown by [Railway health](https://dellivery-ndr-rescue-production-d0a8cca5.up.railway.app/healthz) first. No operator token or personal TMS key is needed.

```powershell
$env:RESCUE_URL = "https://dellivery-ndr-rescue-production-d0a8cca5.up.railway.app"
$env:EXPECTED_REVISION = git rev-parse HEAD
python -m scripts.verify_sandbox --live --hosted --fresh-tenant
```

The [verifier](../scripts/verify_sandbox.py) checks the HTTPS deployment, revision, access controls and evaluation routes before creating a disposable tenant. It sends that tenant’s key to the specified deployment, so use only a trusted origin. It never prints the key. The run creates six synthetic cases, pauses for the rate limit and can use the deployed model budget. The shorter `scripts/smoke.py --live` check starts a conversation without testing writes.

| Check | Required evidence from the sandbox |
| --- | --- |
| Feed | Two distinct pages of 50 records |
| Reattempt, prepaid, address and RTO | No tracked change before approval. After repeating the final message, exactly one matching event and the expected shipment fields. The booking confirmation repeats the requested weekday and slot. The address check verifies a serviceable PIN, a separate city, a corrected house number and a replacement landmark without the rejected one. |
| Cross-city request | No tracked change even after “yes” |
| STOP | One opt-out, persisted flag and silence on further contact |

To test a lost success response, run a separate check with a local evaluator and another fresh sandbox tenant.

```sh
python -m scripts.verify_sandbox --live --fresh-tenant
```

Only this loopback run deliberately discards the first successful reattempt response. It checks that every attempt used the same nonempty idempotency key and identical request bytes, then reads back the exact date, slot and timeline count. Gemini is disabled for this run. Both commands also accept a private disposable `SMOKE_KEY` if you omit `--fresh-tenant`.

For deterministic 429, 500, pagination and rate-limit tests, run `python -m pytest -q tests/test_tms.py`. These use a controlled transport and clock. The browser regression in [demo.spec.ts](../web/guest/demo.spec.ts) covers a different case. When a person sends “हाँ, वापस भेज दें।” again with a new message ID, the desk acknowledges the recorded return and stays resolved. A question still reaches ops. A transport replay of the same ID or an identical retry through the judge API gets no extra reply.

A separate live Gemini check asked “Could the rider swing by tomorrow after work?” on a fresh test shipment. The evaluator proposed the correct date and evening slot. Independent read-back showed zero booking events before “yes” and one matching event after confirmation and response loss. These checks establish integration behavior for those examples only.
