# Rescue desk regression guide

## Arrange the desk

At widths above 780 pixels the desk shows three columns. Drag a six-dot grip onto another panel to move it to that position. Drag either vertical divider to change the adjacent widths. Each panel keeps its width when moved. Click a grip for move options and **Reset layout**, or double-click a divider to restore all three columns. Press Escape to cancel a drag.

With the keyboard, tab to a grip and use the left or right arrow to move a panel. On a divider, the same keys resize it in 16-pixel steps. Home and End jump to the limits. Narrow screens show one panel at a time. The browser remembers only the panel order and relative widths in the layout preference.

## Operator workflow

The selected case stays open when it leaves the current queue. Check the full AWB above the transcript. **Return to inbox** clears the selection. Mobile Back also closes shipment details. The **OP** account button appears when the session has an operator token. A local simulator without authentication has no session to sign out of.

Each polling loop waits three seconds after the previous read finishes. On a failure, the desk shows the last successful view with a retry warning. The queue, selected case and customer chat refresh independently. Late reads cannot replace a newer conversation version.

A failed message stays next to the composer until acknowledged or dismissed. Operators can switch cases and come back to retry it. Unsent drafts and retry controls stay in memory in the current tab. Reloading or closing the page clears them so private text is never persisted in browser storage.

**Retry** reads the latest transcript before resending. If the message is already there, the client clears the warning. Otherwise it sends the same message ID and original conversation version. The server checks the encrypted transcript under the contact lock, including after a restart. A stale confirmation or operator reply requires review. STOP takes precedence over the version check.

For a disputed booking, use the consent timestamp, date, slot, attempt count and local verification reference in **Shipment details**. The sandbox does not issue a receipt number. The local reference identifies the verified request. An uncertain operation remains locked. Confirm any correction with dispatch before recording a follow-up resolution. Closing a follow-up records the decision in the timeline and does not change the original TMS booking.

Expand any other attempt in **Shipment timeline** to see that shipment’s event history. A newer attempt closes older drafts. When a previous write is uncertain, verify dispatch history before acting. New attempts held for this reason support manual review only.

A **Verify opt-out** entry in **Needs ops** means local suppression is in effect and the TMS still needs verification. The desk cannot resume outreach. Customers can also choose **Stop future messages** after a polite closure.

## Reading Analytics

- Select the latest contacted case per AWB before applying report filters. Search and queue tabs narrow the inbox only. Activity retains earlier cases.
- Waiting for a person counts filtered cases requiring review, including blocked writes and uncontacted dispatch reviews. It can differ from the Needs ops tab, which includes claimed cases and respects the inbox search.
- Resolved counts verified bookings, address changes, prepaid requests and returns. Provisional rescues exclude returns. Reply rate and provisional rescue rate use distinct contacted shipments as the denominator. Delivery success requires downstream scans.
- The 30-minute outreach SLA compares the failure timestamp with the first agent message. Missing, timezone-free or inconsistent failure timestamps are excluded and displayed separately. Median resolution measures case opening to verification.
- Spend includes recorded outbound messages, model attempts, cases and operator takeovers across all attempts of selected AWBs. Browser retries of an already recorded message do not create a second message. Illustrative simulator rates are ₹0.30, ₹0.05, ₹0.20 and ₹4.00 respectively. Live rates start blank. Edit rates to model costs for this view. A missing rate or zero recoveries leaves cost per rescue unavailable. Values above ₹10 are flagged. These estimates depend on recorded events and do not measure actual invoices or labor minutes.

## Reproduction

Build the frontend and run the [standard checks](../README.md#verification). The UI suite uses an isolated encrypted simulator store, disables hosted TMS and Gemini access and runs a single browser worker. It exercises slow reads, an outage, dropped responses, operator previews in Hindi and Tamil, STOP, account access, historical filters and small-screen navigation.

For the larger test, run the following separately with the virtual environment active. Allow several minutes for the SQLite import on Windows.

```powershell
$env:CHROME_CHANNEL = 'chrome'
$env:DESK_SCALE = '1'
try { npm.cmd --prefix web run test:e2e }
finally { Remove-Item Env:DESK_SCALE }
```

The fixture imports 40 pages of 50 synthetic NDRs through the polling workflow. Two independent browser contexts load the desk, wait for a refresh, search an AWB and open the matching conversation. The test prints response bytes, navigation to visible rows, refresh request duration and search-to-selection time. It uses local loopback and excludes import time from render timings.

### Local simulator results

On Windows with Chrome, the two desks finished the following checks in one concurrent run. Treat these measurements as a smoke test. The 2,000-row import took just under five minutes before the browser test began. These are the 22 December 2026 audit results.

| Desk | First render | Refresh | Response size | Search and open |
| --- | ---: | ---: | ---: | ---: |
| 1 | 1,708 ms | 226 ms | 859,839 bytes | 333 ms |
| 2 | 2,197 ms | 283 ms | 859,839 bytes | 198 ms |

Both reads completed within the polling interval. That baseline downloaded the full queue every three seconds.

### Conditional refresh

The desk now sends the inbox ETag with subsequent reads. An authenticated, unchanged inbox returns HTTP 304 with an empty body. The browser holds the last snapshot in memory. Sign-out clears it. A case insertion, message, takeover, retirement, worker warning or restart invalidates the snapshot. A changed queue still returns the full summary. Recheck bandwidth under sustained change before expanding to 40 operators.

The simulator timestamps a new failed delivery at creation. Older records with no reliable failure time stay outside the outreach denominator.

On 23 December 2026, the same 2,000-case test passed on both Chrome desks and the runner exited normally. Each initial response was 859,896 bytes. Both subsequent polls returned HTTP 304. Timings below describe one loopback run.

| Desk | First render | Unchanged refresh | Refresh body | Search and open |
| --- | ---: | ---: | ---: | ---: |
| 1 | 2,726 ms | 13 ms | 0 bytes | 269 ms |
| 2 | 2,846 ms | 12 ms | 0 bytes | 161 ms |
