# Dellivery NDR Rescue submission plan

The [discovery note](discovery.md) defines the business targets. The [public repository](https://github.com/Kunal-artist/dellivery-ndr-rescue) contains the review materials and tests. Use the final verified HTTPS root for the submission. Keep keys and private links out of the form. The [desk regression guide](desk-checks.md) describes the simulator checks and limitations.

## Reviewer walkthrough

1. Open the root in a private window. Choose **New case → Cash unavailable**. Send `UPI link bhej do`, then `ஆம், லிங்க் அனுப்புங்கள்`. Show the proposal before confirmation and a single simulator receipt afterwards.
2. Create an **Order refused** case. Send `वापस भेज दीजिए`, then `हाँ, वापस भेज दें।` twice. Check one receipt. Ask a question to open an operator follow-up. Take over and send a delivery clarification.
3. Choose **Try Telegram** and start a [linked demo](bonus.md#telegram-demo). Demonstrate the in-app voice reminder on a separate fresh case. The Settings gear offers an optional [Twilio test](bonus.md#voice-settings) with reviewer-owned credentials. Show STOP and the disabled composer after refresh.
4. Contrast the isolated demo with the [live sandbox verifier](tms-contract.md#reproduce-the-live-check). Explain the durable operation key, forced response loss and independent timeline read-back. Never display tenant credentials.
5. Open Activity and Analytics. Explain the difference between a verified change and a delivered parcel. Show [pilot replay and cost assumptions](evaluation.md). Use the [discovery scorecard](discovery.md) for the week-one rollout discussion.

## Day 1 · Keep operators on the right shipment (M4, M5)

- [x] In `web/src/main.tsx`, run one inbox refresh at a time, schedule the next after completion and show the last successful sync. Do the same for the selected detail. A response taking 3.5 seconds must render even with a three-second poll interval. Retain the last good view with a visible stale warning on errors.
- [x] Scope pending actions to their conversation ID. Submit on A, select B, finish A. B must stay selected with its own draft and controls. When a case leaves a filtered list, keep its identity visible or return to the list with an explanation. Never silently replace an open chat with another customer.
- [x] At 390 px, open Active and send STOP from the linked customer page. Test with two matches and again with one. The desk must explain the opt-out and keep the inbox reachable in both cases. The operator must explicitly choose the next AWB.
- [x] Reset the details panel on back and hide the overlay whenever the mobile queue is showing. In `web/tests/ui-audit.spec.ts`, open details at 360 px, go back, click a different row and assert its AWB. Expose sign-out on narrow screens and verify the authenticated session ends. Check keyboard navigation.
- [x] Give each queue row an AWB suffix, readable status and waiting age. Put uncertain writes and human requests first in Needs ops. Show whether AI or an operator owns the case and exact localized approved reply before sending. Confirm on a Hindi and a Tamil case.

## Day 2 · Recover safely when chat fails (M2, M3, M4, M6)

- [x] In `web/src/Chat.tsx`, track unsent messages separately from polling errors. Preserve the failed text and any newer draft. Give users an explicit retry after a definite rejection. When the response is missing, check persisted state first and reuse the original request identity. Never blindly resend a confirmation. A successful background read must not dismiss an unresolved failure.
- [x] Use separate labels and styling for awaiting consent, applying, verified, rejected and uncertain. Show the confirmed date and slot, confirmation time, write attempts and receipt together. Keep a disputed action locked. Show dispatch review instructions and require a recorded resolution before closing the follow-up.
- [x] Test a lost response after a successful booking, a restart, simultaneous confirmations and STOP during takeover. Require at most one booking effect, no unsupported promises, no outreach after opt-out and no raw contact data in prompts or logs. Cover a PIN outage and a customer correcting only the PIN before consent.

## Day 3 · Make the numbers defensible (M1, M5, G1)

- [x] Feed cards and outcome bars from the same latest contacted record per AWB. Retain all attempts in history. Test a verified booking followed by a new open NDR on that AWB. Both the current resolved and recovered counts should be zero. Label historical actions separately.
- [x] Label the rate **Provisional rescue** and show verified recovery AWBs / distinct contacted AWBs. Display actual reply rate alongside outreach. Keep the time from failed attempt to first contact separate from case-open-to-resolution time. Show missing event timestamps and delivery scans as unavailable.
- [x] Add a cost breakdown for the selected cohort. Divide messaging, model, hosting and human handling spend including failed work by unique verified recovery AWBs. Label estimates, show an unavailable value for missing costs or zero recoveries, and test ₹16 / 2 = ₹8. Flag values over ₹10. Delivered cost remains unavailable pending courier scans.
- [x] Exercise a real 2,000-record simulator import and concurrent desk sessions. Record first render, refresh latency and payload size. Add paged summaries and incremental updates if full reads prevent timely refreshes. Use synthetic data for screenshots.

## Day 4 · Prove the evaluator path (M2–M6, engineering)

- [x] Re-run the [pilot and challenge](evaluation.md) plus fresh, independently written multilingual cases. Include mixed scripts, refused versus disputed orders, time corrections, unsupported Sundays, abuse and delayed confirmations. Score payload, consent, TMS effects and language. The [pilot pack](https://github.com/neeraj0786/aiopen-r2-datasets/releases/tag/dellivery-v1) has only 130 distinct turn sequences across 300 cases. The [judge scenarios](../tests/test_judge_conversations.py) passed on their first run. Treat them as regression cases going forward.
- [x] Recheck the [replacement sandbox](tms-contract.md) on a disposable tenant and verify each of the five writes through the local evaluator, including lost-response recovery.
- [ ] Confirm the organizer's sandbox hostname before sending a key. The [brief host](https://d1koyi9gmfyw6w.cloudfront.net/) failed DNS on 21 and 22 December 2026. The [configured host](https://d2fx6o52qv8n2b.cloudfront.net/) returned matching public API docs. Pin the approved origin through `TMS_BASE_URL`. Never try evaluator keys against multiple hosts.
- [ ] Follow the [runbook](runbook.md) for an authorized HTTPS deployment with persistent storage, one worker, operator authentication and `ENABLE_EVAL=true`. Test both exact POST routes externally with a disposable tenant. Verify pagination, retry budget, PIN check, all five mutations by independent read-back, restart recovery, and one reminder followed by handoff. Confirm evaluator routes are disabled elsewhere.

## Day 5 · Demonstrate the outcome and release

- [ ] Demo a wrong PIN corrected in the same chat, a Hindi or Tamil confirmation and one verified TMS change. Then demonstrate a lost booking response, a correction after booking and an operator takeover. For a wrong slot, show the confirmed proposal, compare with the courier instruction, involve dispatch to correct the existing run and verify before telling the customer. Use the [incident walkthrough](pilot-design.md#walkthrough-for-a-wrong-reschedule).
- [ ] In week one compare matched brand, reason and attempt groups against manual outreach. Track contact within 30 minutes, replies, open queue age, median resolution, corrections, opt-outs, duplicate instructions and cost daily. Stop affected automation on duplicate effects, post-STOP outreach or PII exposure. Use mature delivery cohorts for the four-week RTO and next-attempt goals.
- [x] Verify PIN serviceability and native-script replies with the hosted TMS. Exercise [in-app voice and Activity](bonus.md) locally.
- [ ] Verify one approved trial phone call on a consenting test device if eligible. Keep production outreach disabled pending ops approval of the silence policy.
- [ ] Inspect the full local history for secrets and raw data. After the user supplies the public repository, verify its creation date against brief unlock, preserve local history and check signed-out access. Verify the public README links, deployment and judge instructions from a clean environment.
