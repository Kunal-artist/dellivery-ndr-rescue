# How the rescue desk should work

## One customer journey

A Tamil-speaking customer missed a delivery because the courier could not find their building. The opening question asks for the landmark. They send a corrected address and a five-digit PIN. The agent retains the house and landmark, asks only for the PIN, verifies the replacement with the TMS, then summarizes the change in Tamil. The customer confirms. The TMS accepts the change but its response is lost. The desk sees **Verifying update** until the same operation is acknowledged or read back. The customer receives a single accurate receipt. The courier sees a single change.

This is the primary demo. Run it against a controlled transport that drops the first successful response. Identify fault injection on screen. Also demonstrate a normal request against an isolated live sandbox tenant.

## Application boundary

One Python 3.11 FastAPI process serves the built React/TypeScript client and handles chat, polling and a durable job runner. For this five-day pilot, use SQLite in WAL mode on an attached persistent disk, short transactions, one deployment replica and one application worker. No HTTP calls inside database transactions. Use a replaceable clock for tests. Move the job leases and rate limiter to shared storage before horizontal scaling.

| Entry point | Behavior |
| --- | --- |
| Poller | Pull pages for the configured pilot key, persist page and checkpoint together, deduplicate by tenant and NDR ID. Reconcile overlapping pages. |
| Customer chat | Use an opaque expiring link scoped to one conversation. Render agent, desk and customer messages, free text, language switch and accessible quick replies. |
| Ops desk | Require operator authentication. Show only authorized pilot data. Refresh from a revision cursor every few seconds. |
| Evaluation | Separate tenant namespace and credentials. Use the same orchestrator, rules and TMS client. Disable routes by default. No background bulk outreach for evaluator keys. |

### Fixed evaluator interface

Enable with `ENABLE_EVAL=true` on the competition deployment. Disable with 404 elsewhere. Accept the exact two requests below without extra headers, cookies or redirects. Bind a random, unguessable conversation ID to the supplied key and NDR. Pin outbound traffic to the configured TMS host, disable cross-host redirects and never echo the key. Validate request sizes and redact errors, including framework validation responses.

```http
POST /api/eval/conversations
Content-Type: application/json

{"awb":"<awb>","tms_api_key":"<key>"}
```

```json
{"conversation_id":"<id>","messages":[{"text":"<opening>"}]}
```

```http
POST /api/eval/conversations/{id}/messages
Content-Type: application/json

{"text":"<customer turn>"}
```

```json
{"messages":[{"text":"<reply>"}]}
```

Start by reading the shipment from that key’s TMS. Return only replies for this turn. Wait for required writes and reconciliation before success. Return an empty messages array when suppressed. If the synchronous budget expires with an ambiguous write, return a retriable error with no success claim and preserve the original operation for reconciliation. Measure the budget against the live sandbox during Day 1. Never substitute local sample data.

## State, actions and ownership

Store tenants, shipments, conversations, messages, proposals, operations, scheduled jobs, suppression records and append-only timeline events. Use tenant IDs on every key and query. Store an opaque credential reference, encrypted tenant keys and encrypted private payloads with keys outside the database. Use keyed identifiers for lookup and customer suppression. Keep masked previews separate from restricted transcript content. Expire evaluator secrets and test data after the evaluation window.

1. **Open** one case per tenant and NDR. Record the attempted time, ingestion time, reason and opening. Suppress opted-out contacts before any send. Historical pilot imports belong in a visibly labeled replay cohort, excluded from live outreach metrics.
2. **Interpret** each turn under a per-case lock. Handle contact withdrawal even during takeover or after closure. Check abuse, prohibited promises, human requests and corrections before accepting an affirmative. Determine language by explicit choice, script, Roman Hindi cues, then conversation history. Never let a model authorize writes.
3. **Collect** only missing fields. Parse dates and addresses locally. For uncertain wording or an incomplete time request, optionally ask [Gemini](runbook.md#gemini) to classify masked delivery words. Validate its suggestion, retain explicit local fields and check availability in IST. Fall back to local example matching, clarification and handoff. Use reviewed response templates throughout.
4. **Confirm** a versioned proposal with exact local date and slot, corrected details, prepaid switch or return. An edit supersedes the old version. A bare yes without a pending proposal does nothing. Revalidate availability, brand policy, ownership and suppression before dispatch. STOP needs no confirmation.
5. **Apply** one immutable operation per confirmed proposal. Show pending, verified, rejected or uncertain status. Store the outcome, timeline and receipt atomically after verification. A repeated confirmation cannot issue another action. A later correction to an already applied booking goes to the desk.
6. **Hand off** immediately on request or repeated ambiguity. Proposed no-reply defaults are one reminder at +30 minutes from opening and desk handoff at +90 minutes, subject to ops validation. Any customer reply cancels the silence jobs. A human claim changes the ownership version and cancels bot sends. Show in-flight writes as locked until reconciled. Handback requires an explicit action.
7. **Suppress** on STOP. Persist tenant-wide contact suppression and cancel queued outbound work first. Send only the single direct acknowledgement expected by the sample policy. Reconcile the TMS opt-out with the same key after errors. Enforce suppression on human replies, reminders, new cases and [optional voice outreach](bonus.md).

### Write reliability

Allocate a random `Idempotency-Key` inside the transaction that records confirmation. Enforce uniqueness on (tenant, NDR, proposal version, action). Persist the request body, key and state **before** sending. Every retry, restart and operator reconciliation uses the original key and payload. A new customer decision requires a new version, and an unresolved predecessor blocks conflicting actions.

All requests, including retries and PIN lookups, share a persisted rolling 60-second budget of 30 attempts per key. Prioritize opt-outs, confirmed writes and interactive reads over background scans. Honor `Retry-After`. Start with a 2-second connect timeout and 5-second read timeout, four total attempts with full jitter up to min(4 s, 250 ms × 2^retry). Tune against sandbox timings. Treat validation errors as actionable, auth errors as configuration failures, and timeouts or 5xx after dispatch as ambiguous. Verify by operation reference where available or replay the same key within documented retention. Quarantine unverifiable writes. Never infer success from a generic conflict.

### What the operator sees

Default to an actionable queue sorted by uncertain writes, handoff requests and outreach deadline. Search AWB and filter by brand, failure, language, owner, status and age. Keep the transcript, proposed change and TMS result together. A chronological panel shows actor, timestamp, action, validation, confirmation version, attempts, receipt and handoffs. No raw request logs. Show who controls the conversation. Disable unsafe shortcuts and enforce all actions on the server.

Use the latest contacted case per AWB, then apply report filters. Keep previous attempts visible in Activity. Show contacted (first message sent), replied, resolved (verified re-attempt, address, prepaid or RTO), provisional rescue rate (unique verified recoveries divided by distinct contacted shipments), median resolution time and open age. Track opt-outs and polite closures separately. Show a dash for zero denominators. See the [desk regression guide](desk-checks.md) for precise definitions and limitations.

### Cost and rollout

Calculate ₹ per provisional rescue from all cohort chat, inference, hosting and desk labor costs divided by unique provisional rescues. Include failed attempts and retries in costs. Show unit assumptions and distinguish measured usage from estimated prices. Recalculate per delivered rescue when scans exist. The sample mix implies 183 possible recoveries in 300 examples and a ₹1,830 total budget at ₹10 each **if every one succeeds**. This is a sensitivity check, not a savings forecast.

In week one, assign eligible customers consistently to pilot or desk control within brand, monitor the reason and attempt mix, and reconcile daily against courier scans. Audit every uncertain write, refusal and opt-out plus a language-stratified sample of successes. Track SLA, reply rate, transfer backlog, corrections, retries, duplicate effects, complaints and cost. Compare mature cohorts on final RTO and re-attempt delivery at week four. Estimate avoided freight from incremental returns prevented, with the ₹150–₹200 range. Do not multiply every booking by freight cost.

## Walkthrough for a wrong reschedule

> Ritu, the courier’s run shows the wrong slot. I’ve paused further changes on this shipment. I’ll check the exact date the customer confirmed, what we sent, and what dispatch accepted. I’ll ask dispatch to correct the existing run and verify the result before we tell the customer. If the same issue affects other bookings, I’ll suspend that flow, give your desk the affected list and report back within 30 minutes.

Use that script after placing the hold. Show the operator the timeline, distinguish a parsing error from a duplicate or stale confirmation, and demonstrate one regression test for the actual failure. Do not promise a reversal the API cannot perform.
