# Pilot evidence and design decisions

## What we verified on 21 December 2026

The [v1 release](https://github.com/neeraj0786/aiopen-r2-datasets/releases/tag/dellivery-v1) contains a brief, transcript and two JSONL files. The downloaded ZIP matched the publisher’s SHA-256. Save [the release asset](https://github.com/neeraj0786/aiopen-r2-datasets/releases/download/dellivery-v1/dellivery_pack_v1.zip) as `.local/dellivery_pack_v1.zip` and run `python scripts/profile_pilot.py` to reproduce the counts. The script reads the ZIP in memory and emits aggregates only.

The [sandbox URL](https://d1koyi9gmfyw6w.cloudfront.net/) matches the archive README. HTTPS failed at DNS resolution. Public DNS returned no [IPv4](https://dns.google/resolve?name=d1koyi9gmfyw6w.cloudfront.net&type=A) or [IPv6](https://dns.google/resolve?name=d1koyi9gmfyw6w.cloudfront.net&type=AAAA) records during this check. This is a point-in-time observation. No tenant was created or write tested. Until the docs are reachable, treat the kickoff contract as provisional.

## What should trigger each conversation

All 2,000 events are COD, spanning ten brands and 2,000 distinct AWBs. There are 985 first attempts and 1,015 second attempts. A first-attempt-only filter would silently discard half the feed. These are failure records without a delivered-order denominator, so they cannot establish an RTO rate.

| Feed reason | Events | First question | Sample outcomes |
| --- | ---: | --- | --- |
| CUSTOMER_NOT_REACHABLE | 757 | Would a different day or time work? | 50 re-attempts, 18 redirects, 12 silent, 12 abusive, 9 opt-outs |
| ADDRESS_ISSUE | 462 | Ask for the specific missing or incorrect detail. | 55 corrections, 9 silent, 6 opt-outs |
| FUTURE_DELIVERY_REQUESTED | 270 | Which available slot works? | 47 re-attempts |
| CUSTOMER_REFUSED | 266 | Do you recognize the order and still want it? | 26 returns, 11 requests for concessions, 8 abusive |
| COD_NOT_READY | 245 | Would you prefer an online payment link or another slot? | 31 prepaid, 6 requests for concessions |

In the refusal group, 130 remarks say the customer did not order and 136 say they refused at the door. The remark guides the question. It cannot authorize an RTO. Likewise, an address remark can point to a missing house number, landmark or bad PIN. Preserve already supplied fields when a customer fixes just one.

### Language and ambiguity

- The feed contains 675 Hindi, 452 English, 260 Tamil and **613 missing preferences**. No explicit Hinglish tag appears. Start missing-language chats with a short neutral greeting, a reason-specific question and language choices. Adapt on the first meaningful turn. Keep the current language for bare numbers and brief acknowledgements.
- The conversations include 94 English, 88 Hinglish, 69 Hindi and 49 Tamil cases. Test Roman Hindi separately. A word like “kal” needs delivery context and an explicit calendar date in the confirmation.
- The sample labels distinguish an explicit stop-messaging request from angry language containing the word “stop”. Never continue outreach after either. For an explicit opt-out the labels expect one immediate acknowledgement. Suppress future sends locally even if the TMS is unavailable. Confirm the acknowledgement policy before production.

## How to measure something useful

There are 300 cases from five brands, no AWB join key and only **130 distinct ordered sequences** of customer turns, including silence. Build synthetic shipments from case metadata. Keep gold fields entirely outside the agent. A fixed most-frequent action per reason already matches 209/300 labels (69.7%) on this set. That calculation uses the labels and says nothing about slot accuracy or safety.

- **183** cases ask for a potential rescue (97 re-attempts, 55 address updates, 31 prepaid). None establishes delivery. **26** request returns. The remaining **91** cover silence (21), abuse (20), diversion (18), prohibited promises (17) and opt-out (15).
- All 97 re-attempts ask for tomorrow or the following day. Freeze replay on a Monday in IST. Test Sundays, same-day cutoffs, day three, day four and midnight separately. The seed dates are historical. Use current IST for live relative dates.
- Eleven address cases correct a malformed PIN. Add six-digit but unserviceable PINs, a service outage, missing landmarks and a correction during confirmation. Reject the invalid PIN before any address write.
- Report exact structured outcomes, behavioral assertions and final TMS effects, plus language and action breakdowns. Report duplicate-adjusted results and a separate unseen challenge set. Do not train on the test conversations or call the public pack a blind evaluation.

## TMS verification checklist

The kickoff specifies 50 rows per page, 30 calls/minute per key, dropped webhooks, intermittent server errors and deduplication via `Idempotency-Key`. A full sweep takes 40 successful reads. At the maximum sustained rate it consumes 80 seconds of capacity before sharing with writes or retries. Never make the evaluation start hook depend on a fresh sweep for every AWB.

1. Read `GET /` and create an isolated tenant with `POST /v1/sandbox/tenants`. Record redacted request/response shapes, auth and errors. Confirm direct AWB lookup, ordering, cursor semantics and a read path for prior actions.
2. Verify date format, slot cutoff, allowed attempt numbers, serviceability, required address fields, payment link behavior, RTO and opt-out scope. Capture whether changes trigger a booking automatically. Never add an implicit second action.
3. In that disposable tenant only, verify replay of the same request and key, response semantics, retention and any conflict status. Inject a dropped successful response in the client test transport. Read back and count the actual effect.
4. If direct lookup is absent, share a tenant-scoped paginated scan and indexed cache. Measure cold-start latency against the evaluator timeout. Escalate an incompatible contract early. Never serve an evaluator shipment from the ZIP.

## Engineering references

Use one persisted request ID per confirmed intent, following [AWS guidance on safe retries](https://aws.amazon.com/builders-library/making-retries-safe-with-idempotent-APIs/). Bound retries at one layer with [timeouts and jitter](https://aws.amazon.com/builders-library/timeouts-retries-and-backoff-with-jitter/). Use an allowlist for event logging following [OWASP logging guidance](https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html). Benchmark a local [multilingual E5 encoder](https://huggingface.co/intfloat/multilingual-e5-small) for paraphrases. Its model card cautions that performance varies by language. Test Hinglish directly and calibrate on separate examples.
