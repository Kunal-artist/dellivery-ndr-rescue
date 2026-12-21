# Pilot deployment and incident runbook

## Release gates

The [sandbox contract](tms-contract.md) has been exercised from the local service. Before judging, obtain an HTTPS deployment with persistent storage and repeat end-to-end checks on that deployment. Keep Git local until the submission repository is supplied.

1. Build the repository-root Dockerfile using one application process. Railway configuration is in `railway.toml`. Mount a persistent volume at `/data`, use one replica and avoid overlapping workers during releases. The volume contains case history, opt-out records and the request budget. Confirm free credit, sleep policy and available storage in the account before deploying. The [Railway plan limits](https://docs.railway.com/pricing/plans) list a 0.5 GB free volume. Monitor its use. [Render Free](https://render.com/docs/free) discards local SQLite storage on restart and cannot attach a persistent disk. This build requires persistent storage.
2. Generate a Fernet key using `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` in a trusted terminal. Save it as the service secret `DATA_KEY`. Use a separate long random `OPS_TOKEN` for operator login. Preserve both outside Git. Set `RESCUE_HOME=/data`. Keep request logging disabled in Uvicorn, the platform and error-reporting tools. Protect the storage key separately from backups.
3. Set `TMS_BASE_URL` to the organizer's verified HTTPS origin. Leave `TMS_API_KEY` unset for a simulated desk. Set it to an isolated pilot key only after authorizing the feed import. The poller scans the configured tenant on startup and again two minutes after each complete scan. Feed imports create chat threads. No external WhatsApp or SMS is sent.
4. Set `ENABLE_EVAL=true` on the judge instance. The hooks have no desk login requirement. Keep them disabled elsewhere. Use a fresh disposable tenant and set `RESCUE_URL`, `SMOKE_KEY` and `SMOKE_AWB` locally. Run `python scripts/smoke.py --live`. It starts one conversation and asks a neutral question. Test actual writes and post-restart read-back separately. Remove test secrets when done.
5. Verify `/healthz`, sign-in, scheduled jobs, the customer link and each action. Check an idle wake-up before the deadline. A sleeping service delays polling, reminders and recovery. Keep automatic sleeping off during a time-critical pilot if usage allowances permit. Check warnings in the desk. Free hosting does not guarantee uptime.

## Operating decisions

- Use one operator token for the competition desk. Live customer records require stronger individual operator identities, retention controls, audit access and a review of platform logs before rollout. Rotate the token by replacing its value and restarting. Customer links are bearer capabilities in the URL fragment. They expire after one day.
- The customer chat is a browser inbox. A posted opening counts as contacted. Actual reach, payment and delivery need downstream evidence. Use the operator link icon to open the customer side. The operator can take over, send reviewed templates in the current language and return control. Operator free text and arbitrary manual TMS mutations are disabled.
- Delivery dates use Asia/Kolkata. The provisional morning, afternoon and evening cutoffs are 12:00, 17:00 and 21:00 IST. The desk uses +30 minutes for a single reminder and +90 minutes for handoff, allowing at least 60 minutes after a delayed reminder. A customer reply or operator claim cancels the silence timer.
- The simulator keeps TMS effects in memory. SQLite persists the application's encrypted case journal across restarts. Use the lost-response and crash tests for deterministic recovery demonstrations.

## Gemini

Set `GEMINI_API_KEY` in the server secret manager. Leave it blank for local-only interpretation. Restart after changes. The same client serves the desk and evaluator. Use synthetic data for the competition. Review [Google's data-use terms](https://ai.google.dev/gemini-api/terms) before any customer rollout.

- Address flows, numbers, email markers, common address terms and long input skip external inference. Only allowlisted words from the latest message survive. Unknown words and known customer, brand and address tokens are masked. Context includes language, pending flow and missing day or slot. No shipment, transcript, amount, key or identifier belongs in the prompt. The restricted vocabulary can lose meaning, especially in slang.
- A valid response supplies only four enumerated fields. The workflow can ask questions, offer an action, show a locally sourced amount, explain a failed attempt or hand off. Only the local confirmation rules permit a delivery change. Check the timeline for the suggested intent or failure category. A configured key alone cannot prove model availability.
- The app caps inference at eight calls per rolling minute per process with a two-second connect and five-second read timeout. It pauses for 60 seconds on 429 and common key or configuration errors. Project limits can be lower. Timeouts, invalid output and cooldowns fall back to local parsing, clarification and handoff. Avoid enabling request-body or HTTP-header tracing. Rotate an exposed key and restart.

## Recovery

**Wrong or uncertain booking.** Check the proposal, exact customer confirmation, action history and receipt fingerprint. A pending or uncertain booking is locked against another business action. The client tries up to four requests in one cycle. A retryable failure can trigger two further cycles with the same key. A quarantined result requires independent TMS verification. Never start a second case to force a new booking. If a correction is required, ask dispatch to correct the existing instruction and verify it. Use the [ops walkthrough](pilot-design.md#walkthrough-for-a-wrong-reschedule).

**Safety event.** Stop the service if duplicate effects, post-opt-out messaging or personal data exposure occurs. Preserve the encrypted journal. Reconcile queued requests, check suppression and isolate any affected cohort before restarting. Keep a failed TMS opt-out suppressed locally. Do not contact the customer to ask whether they opted out.

**Restore.** Stop the worker before copying the complete volume, including any SQLite WAL files. Preserve the matching encryption key. Restore to an isolated directory and verify integrity, pending operations and opt-out state before reconnecting. A replaced encryption key would make older payloads unreadable. Key rotation requires an offline data migration. After evaluation, retire test credentials and remove disposable data under an agreed retention policy.
