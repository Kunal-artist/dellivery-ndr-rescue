# Core competition audit · 22 December 2026

The [follow-up stress run](evaluation.md#local-stress-tests-on-22-december-2026) adds new cases and a clean-install check. Results below describe the earlier audit snapshot.

The seven categories below account for 100 points. The checks establish local behavior and sandbox effects. Hidden conversations, public deployment and the judges’ score remain unverified.

| Area | What changed or was checked | Reproducible evidence |
| --- | --- | --- |
| Discovery · 10 | Defined the RTO denominator, separated the desk clock from failure-to-resolution time, and recorded the need to reconcile late and missing feed events. | [Discovery note](discovery.md) and [week-one measures](pilot-design.md#cost-and-rollout) |
| TMS integration · 15 | Checked the 30-per-minute budget, pagination, backoff, cooldown and restart behavior. A truncated success now retries with the original body and idempotency key. | [Transport tests](../tests/test_tms.py), [workflow regressions](../tests/test_audit_workflow.py) and [sandbox read-back](tms-contract.md) |
| Conversation agent · 20 | Bound action-specific approvals to the proposal. Added payment dispute handoff, negative and corrected times, mixed-script confirmations and missing landmark handling. Verified one reminder and eventual handoff under simulated time. | [42 dialogue cases](../tests/test_audit_dialogue.py), [judge scenarios](../tests/test_judge_conversations.py) and [timer and workflow tests](../tests/test_workflow.py) |
| Write-back and timeline · 15 | A newer attempt retires older drafts in the same transaction. Replayed and delayed events cannot trigger outreach. Unverified prior writes require dispatch review. Operators can expand other attempts for the same tenant and shipment. | [Workflow checks](../tests/test_audit_workflow.py) and [review procedure](runbook.md#recovery) |
| Ops console · 15 | Checked live updates, filters, human takeover, failed sends, mobile navigation and shipment-level metrics. Failed opt-outs stay visible in Needs ops. Two desks searched 2,000 synthetic shipments concurrently. | [Browser checks](../web/tests/ui-audit.spec.ts) and [scale results](desk-checks.md#local-simulator-results) |
| Safety · 10 | STOP suppresses other open conversations and future outreach for the normalized Indian mobile number within the same tenant. Migrated older suppression records. Honored upstream opt-outs. Checked private prompts, sanitized errors, template-only replies, refusal and abuse handling. | [Gemini tests](../tests/test_gemini.py), [API checks](../tests/test_api.py) and [contact tests](../tests/test_audit_workflow.py) |
| Engineering · 15 | Added startup, auth, judge route, restart and frontend asset checks. Added CI for lint, tests, browser flows, challenge conversations and a Docker smoke check. | [Release checks](../tests/test_release.py), [CI configuration](../.github/workflows/verify.yml) and [deployment runbook](runbook.md) |

## Verification results

- 30 of 42 new dialogue cases and 10 new workflow checks exposed failures before their fixes. The full Python suite now passes 392 tests, including all new cases. Starlette reports a TestClient deprecation warning.
- The local agent scored 300/300 pilot and 40/40 challenge conversations with Gemini disabled. Only 130 pilot turn sequences are distinct. Eight additional synthetic scenarios passed through both exact evaluator routes on their first run, including lost responses, changed instructions and cases requiring no write. Use these cases for regression testing. Production accuracy remains unknown.
- The local evaluator used a disposable tenant on the [replacement TMS](https://d2fx6o52qv8n2b.cloudfront.net/). Two pages were distinct. The remote timeline contained exactly one booking, one address change, one payment-link request, one return and one opt-out across five fresh shipments. The booking reply was deliberately dropped after success. No live Gemini calls were made during this audit.
- Ruff, TypeScript and the production Vite build passed. The local server loaded the new frontend and reported healthy workers. All 14 [browser checks](../web/tests) passed across customer and operator experiences. The separate 2,000-row check measured refreshes of 226 ms and 283 ms on this machine.

## Remaining submission gates

1. Confirm the judging TMS origin with the organizer. The original brief hostname failed DNS here. Keep the tested replacement pinned unless the organizer supplies another origin. Never forward evaluator credentials to fallback hosts.
2. Publish only when the owner supplies a public repository created after unlock. Verify signed-out access and review all commits for private files and secrets. The local history scan covers common credential patterns and known private filenames only.
3. Deploy one process on persistent storage, set private service credentials and enable the evaluator for judging. Docker is unavailable on this machine. The CI container job and the public deployment have yet to run. Run `python scripts/smoke.py --judge` against the trusted HTTPS service, then exercise both endpoints on fresh disposable shipments, inspect actual TMS effects, restart and verify recovery.
4. Confirm the pilot's cutoff policy and downstream delivery scans before reporting actual RTO, re-attempt success or savings. The current rescue percentage counts verified alternative arrangements. A payment link does not prove payment or delivery.
