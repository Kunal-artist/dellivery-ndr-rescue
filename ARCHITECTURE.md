# Dellivery NDR Rescue architecture

A single FastAPI process serves the React desk, customer chat and evaluation API. The same [workflow](app/workflow.py) runs in all three paths. The server chooses the data store, transport and permitted integrations for each path.

## System diagram

```mermaid
flowchart TD
    Reviewer["Incognito browser · /"] -->|Start session| Pool[Guest pool]
    Pool --> G["Disposable workflow per session"]
    G <--> Memory[(In-memory SQLite)]
    G <--> Sim["Private TMS simulator"]
    Ops["Authorized operator · /operator"] -->|Operator token| D[Configured desk]
    D <--> Local[(demo.sqlite)]
    D <-->|If configured with a TMS key| L[Live workflow]
    Judge["Judge · /api/eval/conversations"] -->|AWB and sandbox key| L
    L <-->|Read and journal| Disk[(live.sqlite)]
    L <-->|Poll, look up, update and verify| Client[Rate-limited TMS client]
    Client <--> Sandbox[Hosted TMS sandbox]
    D -.->|Optional masked hint| Model[Gemini]
    L -.->|Optional masked hint| Model
    Chat["Customer · /chat"] -->|Scoped link| Access[Resolve one desk and case]
    Bot["Private Telegram chat"] <-->|Opt-in webhook and replies| Bridge["Telegram adapter"]
    Bridge <-->|One linked demo case| G
    Access --> G
    Access --> D
```

The configured desk uses a simulator when no TMS key is set. With a key it uses the live workflow and polls the tenant feed. The evaluator performs a direct lookup for the supplied AWB. It does not import a judge’s tenant into the public inbox.

The optional [Telegram adapter](app/telegram.py) pairs a private chat with one fresh simulator case using a five-minute, single-use invitation. The operator and customer share one consent version. The adapter checks Telegram's webhook secret, ignores duplicate updates and relays operator and reminder messages. Bindings expire with the guest workspace and are held only in memory. The [setup guide](docs/bonus.md#telegram-demo) describes host secrets and opt-out.

The [voice settings page](web/src/Settings.tsx) is a separate browser document. Its connection policy allows the Twilio Accounts REST path and excludes the desk API. A direct browser request uses the reviewer's own test credentials for a simulation, or checks an active trial account and consent before a manual real call. These requests do not alter shipment state or enable server reminders. The desk, chat and evaluator retain their same-origin connection policy.

## One failed delivery

1. **Ingest.** The [client](app/tms.py) pages through open NDRs and observes the per-key limit of 30 requests per minute. The workflow stores the cursor, deduplicates by tenant and NDR ID and checks existing opt-outs. A newer attempt retires stale proposals.
2. **Clarify.** The [dialogue engine](app/dialogue.py) chooses an opening from the failure reason and detects the language on each turn. Rules and local intent matching cover common requests. When enabled, [Gemini](app/gemini.py) can supply a structured hint for ambiguous wording. Unsupported or sensitive turns stay local.
3. **Propose.** Validate the date in India time, the delivery window, PIN coverage, city and brand permissions. Summarize a single proposed operation. A correction replaces the proposal. An affirmative reply must match the pending operation. STOP suppresses contact immediately.
4. **Commit.** Under the contact lock, save the consent, operation ID and payload before the first TMS request. Send the same idempotency key on retries. A successful response must match the shipment and action. Only then report success and record a receipt fingerprint.
5. **Recover.** A lost acknowledgement triggers a retry with backoff. The client observes Retry-After. On retry exhaustion, the worker resumes the recorded operation or leaves it for reconciliation. An uncertain shipment cannot accept a conflicting booking. The [sandbox verifier](scripts/verify_sandbox.py) drops a successful response locally and counts the remote effects independently.
6. **Review.** Takeover pauses automation. Operators can use localized quick replies or checked custom text. A correction after resolution creates a follow-up and preserves the original receipt. Dispatch must verify the outcome before closure. A thank-you remains visible without triggering a second operation.

## Data model

| Storage | Identity and relationships | Purpose |
| --- | --- | --- |
| `cases` | Primary key `id`, unique pair `tenant, ndr_id` | Indexed status, contact digest, update time and version. The encrypted document contains the NDR, credential, dialogue state, transcript, timeline, call and operation journal. |
| `shipments` | Case ID and indexed digest of tenant plus AWB | Finds related delivery attempts without a cleartext AWB index. |
| `stops` | Composite key `tenant, contact` | Suppresses subsequent contacts across attempts. Where a phone is unavailable the workflow falls back to the AWB. |
| `call_deadlines` | Case ID and due time | Wakes a silent case to handle ringing, timeout or handoff. |
| `checkpoints` | Tenant and sealed cursor | Resumes paginated feed import. |
| `tms_budget` and `calls` | Separate quota databases for TMS reservations and model timestamps | Enforce rolling request budgets across service restarts on persistent storage. |

The [store](app/store.py) checks the version before saving. Customer and operator message IDs distinguish network retries from new messages. A delayed confirmation cannot silently approve a replacement proposal. The desk uses a session-specific ETag for inbox polling.

## Access and privacy

- **Public demo.** [GuestPool](app/guests.py) creates a fresh encryption key, memory database, simulated transport and 16 fixtures per session. The browser keeps its temporary access token in tab session storage. A separate chat capability grants access to one case. A session identifier alone cannot authorize either route.
- **Resource limits.** The process allows 48 concurrent demos and 12 starts per rolling minute. Each demo shares 180 reads and 40 write requests per minute across the desk and its customer chats, with 200 write requests total. Excess requests receive HTTP 429. The reset control revokes the old session. An inactive session expires after 30 minutes without requests. The hard lifetime is two hours. Polling counts as activity.
- **Private desk.** A separate operator token protects hosted access. The service refuses to start with absent or invalid host secrets. Public demos cannot be enabled on a connected TMS desk. Demo sessions cannot call Gemini, Twilio or the external TMS.
- **Evaluator.** Enable only for judging. Its initial POST accepts a disposable TMS key. Treat the returned conversation ID as a capability. App access logs are disabled, but hosting infrastructure can retain URL paths. Restrict access to provider logs.
- **Customer data.** The [privacy filter](app/privacy.py) normalizes text and detects sensitive fields. Only the allowed vocabulary reaches the optional classifier. Reviewed responses and local checks govern consent and actions. Transcripts remain visible to the authorized desk. Use only fictional customer data for the competition.

## Operational trade-offs

| Choice | Benefit | Limit and next step |
| --- | --- | --- |
| One worker, encrypted SQLite documents and a persistent volume | Simple deployment, transactional journal and restart recovery | Locks, quotas and demo routing assume one process. Horizontal scaling needs shared leases, a durable queue and shared session routing. |
| Disposable demo state | Independent, repeatable reviews without customer data or external spend | Restarting the service clears guest work. Refresh starts a fresh session if the old session has expired. |
| Local dialogue with optional classification | Predictable confirmations during provider outages | Unfamiliar language can require clarification or an operator. Evaluate new phrases on held-out conversations. |
| Polling and a 15-second timer worker | No external queue or TMS webhook registration | Sleeping instances delay intake, the one reminder and optional voice follow-up. See [operating rules](docs/runbook.md). |
| Provisional rescue metric | Counts verified recovery instructions promptly | A booking or prepaid link does not prove delivery. Join downstream completion and RTO events before claiming savings. |

See [discovery](docs/discovery.md), [sandbox evidence](docs/tms-contract.md), [release checks](docs/release.md) and the [wrong-reschedule walkthrough](docs/pilot-design.md#walkthrough-for-a-wrong-reschedule).
