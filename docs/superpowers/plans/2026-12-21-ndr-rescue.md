# Dellivery NDR Rescue Implementation Plan

> **For agentic workers** — Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal** — Ship a deployed multilingual rescue desk with verifiable TMS actions in five working days.

**Architecture** — The customer chat, operator and evaluator use one state machine. A transactional operation journal preserves confirmed actions across failures. A local language model helps classify masked text while deterministic policies govern writes.

**Tech stack** — Python 3.11, FastAPI, Pydantic, HTTPX, SQLite WAL, cryptography, ONNX Runtime, React, TypeScript, Vite, pytest and Playwright.

**Spec** — Read [pilot design](../../pilot-design.md), [discovery](../../discovery.md) and [evidence](../../pilot-research.md) together.

## Global constraints

- Use the two exact evaluator routes and bodies in the design. `ENABLE_EVAL=true` on the judge deployment only. Use the supplied key for real TMS reads and writes.
- Enforce 30 requests/minute/key across all callers. The feed is paginated at 50 according to kickoff. Pass `Idempotency-Key` on every mutation.
- Today through day +3 in Asia/Kolkata, no Sundays, morning/afternoon/evening. Confirm every business change. STOP overrides normal conversation state.
- English, Hinglish, Hindi and Tamil. No personal details in prompts or logs, no refunds, discounts or free-delivery promises.
- Commit locally on main after each green milestone. Keep pilot files and credentials ignored. No GitHub CLI or remote until the user supplies a new public repository created after unlock.
- All checkboxes below are future work. The discovery draft, archive profiling and design are already in this repository.

## Review focus

| Risk | Required test |
| --- | --- |
| A response disappears after the courier run changes | T2 restarts, replays one key and counts one remote effect. |
| Two tenants use an identical AWB | T3 proves independent reads, credentials and timelines. |
| “Yes, but Friday instead” crosses midnight | T5 invalidates the previous proposal and requests confirmation again. |
| STOP or operator claim races a timer | T6 checks every send against current suppression and ownership. |
| An evaluator gets a correct label with an incorrect payload | T8 rejects wrong fields, early writes and duplicated side effects. |

## Day 1 · Establish the integration contract

### T1. TMS reads and deployment skeleton · M2

**Create** `pyproject.toml`, `.env.example`, `app/main.py`, `app/tms.py`, `app/budget.py`, `docs/tms-contract.md`, `tests/test_feed.py`, `tests/fake_tms.py`.

- [ ] Read the live docs and execute the [verification checklist](../../pilot-research.md#tms-verification-checklist) in a disposable tenant. Record real paths, headers and sanitized schemas. If DNS still fails, build the fake behind the interface and leave the live gate open.
- [ ] Set up the package and test dependencies with `python -m pip install -e ".[test]"`. Add failing `test_scan_overlap_429_and_500` and `test_budget_per_key`. Simulate 40 pages, one repeated page, a transient failure and a changed cursor. Assert 2,000 unique IDs and at most 30 calls in any rolling minute per key.
- [ ] Run `python -m pytest -q tests/test_feed.py` and confirm the missing client fails the suite.
- [ ] Implement `Tms.pages(tenant: Tenant) -> AsyncIterator[Page]`, `Tms.lookup(tenant: Tenant, awb: str) -> Ndr` and `Tms.serviceable(tenant: Tenant, pin: str) -> bool`. A failed check raises an unavailable error. Add the shared budget, timeouts and retry rules from the design, plus `GET /healthz`.
- [ ] Rerun the suite green. Measure cold and warm AWB lookup with the real tenant when reachable. Commit `Add rate-limited TMS reads and resumable pagination`.

### T2. Durable writes before conversational complexity · M2, M4

**Create** `app/schema.sql`, `app/store.py`, `app/operations.py`, `tests/test_operations.py`. **Modify** `app/tms.py`, `tests/fake_tms.py`.

- [ ] Add `test_commit_then_disconnect_then_restart`. Force the fake to apply a booking, drop the response, then restart the service on the same DB. Assert `len(remote.bookings) == 1`, `len(set(remote.keys)) == 1` and one terminal receipt. Add concurrent confirms, 422, persistent 500, key conflict and uncertain-write cases.
- [ ] Run `python -m pytest -q tests/test_operations.py` and confirm missing journal failure.
- [ ] Implement `Store.confirm(proposal: Proposal) -> Operation`, `Tms.apply(op: Operation) -> Receipt` and `dispatch(op_id: str) -> Result`. Enforce immutable request identity, encrypted stored secrets, job leases and the pending/verified/rejected/uncertain transitions in the design.
- [ ] Rerun green. Inspect masked timeline ordering after recovery. Commit `Persist confirmed TMS operations and reconcile lost responses`.

The central integration test should cross the process boundary. Use a disposable database and a fake TMS that retains its own state across restarts.

```python
async def test_commit_then_disconnect_then_restart(service, remote, proposal):
    operation = service.store.confirm(proposal)
    remote.drop_next_response_after_commit()
    await service.run_one_attempt(operation.id)
    assert len(remote.bookings) == 1
    assert service.receipts(operation.id) == []
    recovered = await service.restart()
    await recovered.dispatch(operation.id)
    assert len(remote.bookings) == 1
    assert set(remote.keys) == {operation.idempotency_key}
    assert len(recovered.receipts(operation.id)) == 1
```

**Day gate** — Demonstrate one confirmed booking and one remote effect despite a dropped response. Clearly label a fake-only result. A live contract failure remains a deployment blocker.

## Day 2 · Ship one complete path and the privacy controls

### T3. Unreachable customer through the real evaluator surface · M3, M4, engineering

**Create** `app/eval_api.py`, `app/conversations.py`, `app/ingest.py`, `tests/test_eval_api.py`. **Modify** `app/main.py`, `app/store.py`, `app/schema.sql`.

- [ ] Add `test_identical_awb_two_keys`, `test_eval_disabled`, `test_poll_restart` and `test_wait_for_receipt`. Post the exact documented JSON. Assert one opening per NDR, no mutation before yes, isolated key usage and a committed write before the final HTTP success.
- [ ] Run `python -m pytest -q tests/test_eval_api.py` and observe missing routes.
- [ ] Implement `start(tenant: Tenant, ndr: Ndr) -> Conversation` and `receive(cid: str, text: str) -> list[Reply]` for the English re-attempt path. Register exact routes, opaque IDs and the journal from T2. Persist poll checkpoints with imports. Never bulk-poll an evaluator tenant on startup.
- [ ] Rerun green and exercise one sandbox AWB end to end. Commit `Connect polling and evaluator turns to one booking workflow`.

### T4. Safety and contact preferences · M6

**Create** `app/privacy.py`, `app/policy.py`, `tests/test_safety.py`. **Modify** `app/conversations.py`, `app/main.py`, `app/schema.sql`.

- [ ] Add `test_stop_during_outage`, `test_angry_stop_phrase`, `test_no_secrets_in_validation_or_trace` and `test_no_promises`. Inject synthetic names, phones, addresses, tokens and errors. Assert no canary in logs or model inputs, one acknowledgement for explicit STOP, no later contact and no commercial promises.
- [ ] Run `python -m pytest -q tests/test_safety.py` and verify the first breach is detected.
- [ ] Implement `mask(text: str) -> SafeText`, `suppress(contact: Contact) -> Operation` and `can_send(contact: Contact, owner_version: int) -> bool`. Keep raw address turns outside the model. Turn off request body logging, sanitize exceptions, enforce opt-out before ownership and retry the TMS opt-out through T2.
- [ ] Rerun both Day 2 suites green. Commit `Block unsafe sends and keep private data out of inference and logs`.

## Day 3 · Multilingual resolution and handoff

### T5. Intent, collection and confirmation · M3, G2, script and PIN bonuses

**Create** `app/intent.py`, `app/slots.py`, `app/address.py`, `app/templates.json`, `config/brands.json`, `tests/test_dialogue.py`, `tests/test_slots.py`. **Modify** `app/conversations.py`, `app/policy.py`.

- [ ] Add a table-driven test for all five openings and nine gold behaviors in every language. Include script changes, missing preference, negation, corrections after midnight, invalid Sunday, unavailable service, a PIN-only correction and disallowed brand actions. Assert exact payload and zero writes on ambiguity.
- [ ] Run `python -m pytest -q tests/test_dialogue.py tests/test_slots.py` and verify unsupported paths fail.
- [ ] Implement `interpret(text: SafeText, state: State) -> Intent` with deterministic high-priority rules and local E5 similarity for paraphrases. Pin the model revision, cache reviewed examples at startup, tune confidence on separately authored examples and measure memory and latency. Keep inference away from authorization and customer copy.
- [ ] Implement `propose(state: State, intent: Intent, now: datetime) -> Proposal | Question`. Preserve previous fields, normalize Unicode digits, validate six-digit PINs via T1, render absolute dates, invalidate changed proposals and require fresh confirmation. Emit a single prepaid action, with the link owned by TMS.
- [ ] Add per-brand tone, languages and allowed actions with safe defaults. Enforce at rendering and dispatch. Review Hindi and Tamil text with a fluent reader before rollout. Rerun green and commit `Collect and confirm multilingual recovery actions under brand policy`.

### T6. Silence and ownership races · M3, M5

**Create** `app/jobs.py`, `app/ownership.py`, `tests/test_ownership.py`. **Modify** `app/main.py`, `app/conversations.py`, `app/schema.sql`.

- [ ] Add `test_timer_restart`, `test_claim_races_reminder` and `test_stop_after_claim`. Advance a fake clock past 30 and 90 minutes twice. Assert exactly one reminder then handoff for silence, no reminder after a reply and no bot send after claim.
- [ ] Run `python -m pytest -q tests/test_ownership.py` and confirm missing scheduler failure.
- [ ] Implement `run_due(now: datetime) -> int` and `claim(cid: str, actor: str, version: int) -> State`. Use unique job keys, transactional owner versions, explicit handback and checks immediately before delivery. Keep necessary reconciliation alive after a claim.
- [ ] Rerun green and commit `Schedule a single reminder and serialize operator takeover`.

## Day 4 · Customer experience and operator control

### T7. Live chat, desk and measurable outcomes · M4, M5, G1

**Create** `app/desk.py`, `app/metrics.py`, `web/package.json`, `web/src/Chat.tsx`, `web/src/Desk.tsx`, `web/src/Timeline.tsx`, `web/src/main.tsx`, `web/tests/rescue.spec.ts`, `tests/test_metrics.py`. **Modify** `app/main.py`.

- [ ] Add two-browser tests for mobile chat and authenticated desk. Assert filters drill into the right cases, claiming pauses the bot, handback resumes it, the desk can send a policy-safe reply and one tenant cannot see another. Seed five eligible shipments with two rescues and one RTO. Assert three resolved, 40% provisional rescue and ₹8 per rescue on ₹16 total cost.
- [ ] Run `python -m pytest -q tests/test_metrics.py` and, from `web/`, `npm run test:e2e` after setting up Vite and Playwright. Observe missing metrics and views.
- [ ] Implement `metrics(cohort: Cohort) -> Scorecard`, authenticated `/api/ops/*` reads and ownership commands, scoped `/api/chat/*` endpoints and incremental updates every three seconds. Reuse T3 and T6 for all actions. Require authenticated operator sessions and CSRF protection. Allow reviewed human replies and structured actions through the same safety checks.
- [ ] Build the chat and desk described in the design. Include loading, stale, empty, retry and suppressed states. Verify keyboard access and script rendering at 360 px and 1440 px. Show received, confirmed and applied times separately.
- [ ] Rerun green, run `npm run build` inside `web/` and commit `Give customers and the NDR desk a shared live case history`.

### T8. Replay and challenge set · G1, engineering

**Create** `scripts/evaluate.py`, `tests/test_scoring.py`, `tests/challenge.jsonl`, `docs/evaluation.md`. Reuse `scripts/profile_pilot.py` and `tests/fake_tms.py`.

- [ ] Add scorer tests that deliberately swap morning and evening, omit a landmark, accept a rejected PIN, duplicate a write and promise a discount. Require a failure for each despite correct action labels. Write 40 original challenge conversations, ten per language, before tuning.
- [ ] Run `python -m pytest -q tests/test_scoring.py` and observe missing scorer.
- [ ] Implement `replay(case: CaseInput, clock: Clock) -> Trace` and separate `score(trace: Trace, gold: Gold) -> Verdict`. Generate a synthetic NDR from non-gold metadata, use Monday 2026-12-21 09:00 IST for pack replay, advance time for silence and exercise the real turn handler with a deterministic TMS fake. Keep malformed and unserviceable PIN tests distinct.
- [ ] Run `python scripts/evaluate.py --suite pilot` and `python scripts/evaluate.py --suite challenge`. Require 300 and 40 scored cases respectively. Publish aggregate actions, exact matches, duplicate-adjusted results, behavior checks, per-language errors, latency and costs. Compare with classifier disabled. No private text in reports.
- [ ] Rerun the scoring suite green. Commit `Measure structured outcomes and side effects across pilot and challenge cases`.

## Day 5 · Prove and release

### T9. Deployment, recovery and walkthrough · M1–M6, engineering

**Create** `Dockerfile`, `.dockerignore`, `tests/test_release.py`, `scripts/smoke.py`, `docs/runbook.md`. **Update** `README.md`, `docs/discovery.md`, `.env.example`.

- [ ] Write `test_restart_pending_write`, `test_deployment_eval_flag` and `test_static_assets_exclude_secrets`. Run `python -m pytest -q tests/test_release.py` against a clean build and confirm missing release pieces fail.
- [ ] Build one container and persistent volume, bundle static assets and pinned model, configure external secrets, HTTPS, liveness and readiness, and keep the worker running. Exclude raw data, credentials, Git and tests from the shipped image. Use a temporary build environment if Docker is absent locally.
- [ ] Document setup, migration, restore, operator login, key rotation, polling pause, incident hold and safe reconciliation. Keep discovery within two pages. Include links to evidence, live chat, desk and evaluation results.
- [ ] Run `python -m pytest -q`, both replay suites and, in `web/`, `npm ci`, `npm run build`, `npm run test:e2e`. Require green tests and zero duplicate bookings, post-STOP contact, sensitive log leaks or false promises. Aim for ≥95% exact pilot outcomes and report misses honestly.
- [ ] Set `ENABLE_EVAL=true` for the judge instance. Run `python scripts/smoke.py --live` on a disposable tenant with secrets from environment. Check both exact hooks externally, all mutation types by read-back, a dropped write response, takeover, serviceability and a real restart. Label unverified features explicitly.
- [ ] Rehearse the [wrong-reschedule walkthrough](../../pilot-design.md#walkthrough-for-a-wrong-reschedule), explain the ₹10 threshold and show which business outcomes require delivery scans. Commit `Package the pilot, recovery runbook and verified release checks`.
- [ ] Inspect tracked files and history for secrets. When the user supplies the new public repository for submission, verify its creation date and visibility, preserve commit history, and verify the submitted URL from a signed-out session. No publication during planning.

## Priority if time slips

Keep the two hooks, lost-response proof, four languages, STOP, serviceable PIN, takeover, metrics and deploy checks. Simplify brand customization and visual analytics first. Reducing scope never permits a false success response. Defer voice because the kickoff assigns silence to the desk after one reminder. Revisit only with an approved contact policy, consent, a provider and a test number.
