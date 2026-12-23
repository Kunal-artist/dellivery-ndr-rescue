# Dellivery NDR Rescue

A five-day pilot to help customers fix failed COD deliveries in English, Hinglish, Hindi and Tamil, with a verifiable instruction for the courier and a human desk for exceptions.

**Current status** — Local pilot with chat, an ops desk, persistence, a scheduler and optional Gemini interpretation. Both evaluator routes have been exercised locally against the [hosted sandbox](https://d2fx6o52qv8n2b.cloudfront.net/). [Live verification](docs/tms-contract.md) covers five outcomes and a lost booking response. Public deployment is pending.

**[Bonus demo](docs/bonus.md)** — Open Activity for trends and status drill-down. In the simulator choose New case → any issue → Demo voice call → View customer call before sending a reply. The browser plays offline prompts in four languages. The optional one-device phone trial is disabled by default.

## Run locally

Use Python 3.11 and Node 24. From the root in PowerShell, run the following commands.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
npm.cmd --prefix web ci
npm.cmd --prefix web run build
.\.venv\Scripts\python.exe -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8062 --no-access-log
```

Open [the desk](http://127.0.0.1:8062/). No account or model key is needed for loopback simulation. Synthetic cases, a local encryption key and the SQLite databases live in the ignored `.local/` directory. Use a fresh `RESCUE_HOME` for a new demo.

### Enable Gemini

1. If the repository root has no `.env` file, copy `.env.example` to `.env`. Enter your key after `GEMINI_API_KEY=` in `.env`. Keep it out of Git, screenshots and the frontend. The default model is `gemini-3.1-flash-lite`.
2. Restart with `.\.venv\Scripts\python.exe -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8062 --no-access-log --env-file .env`. The [health endpoint](http://127.0.0.1:8062/healthz) reports whether the key was loaded. It makes no billable request.
3. Start an unreachable-customer case. Ask “How much do I owe the rider?” and then “Could the rider swing by tomorrow after work?” Both now work locally. Sunday requests need a different date. To exercise optional Gemini routing, try “What balance is still due to the rider?” and check **Gemini interpretation** in the timeline.

The server caps model attempts at 20 per rolling 24 hours per data directory, shared by the desk and evaluator. Use `GEMINI_DAILY_LIMIT` to lower the cap. Local rules continue working after the limit is reached.

Gemini receives selected delivery words and limited state for uncertain messages through [structured output](https://ai.google.dev/api/generate-content). The server validates its intent, day, slot and language. It supplies amounts from the shipment, renders reviewed replies locally and requires explicit consent. Address collection, identifiers, STOP and confirmations stay local. An unavailable key, timeout, quota limit or malformed response leaves the local workflow available. See [operating limits and privacy](docs/runbook.md#gemini).

### Try a delivery

1. Select **New case** and choose **Cash unavailable**. The chat opens immediately. Type in English, Hinglish, Hindi or Tamil and the agent follows the customer's language. The simulated greeting starts in English. Click the external-link icon beside **Take over** for the customer's view. The link grants access to one chat for 24 hours. Keep it private.
2. Enter “UPI link bhej do” and check that the desk shows a proposal. Confirm with “Haan”. Look for the verified prepaid action in the timeline. The simulator never charges a customer or sends an actual payment link.
3. Start an address case. Try “Flat 12, Garden Road, near Library, pin 999999” followed by “560001”. Confirm the corrected details. The simulator uses test PINs. Geographic serviceability requires the live TMS.
4. Take over another chat, pick a localized approved reply and hand it back. Only the human can reply during takeover. Handback discards pending proposals. Send STOP to observe suppression.

## How it works

An HTTPX adapter polls a configured tenant and shares its rolling rate budget with interactive reads, checks and writes. A FastAPI service routes events through the same workflow used by the chat and the two evaluator hooks. Local multilingual parsing and a small character n-gram nearest-example classifier propose actions. Only explicit confirmation can authorize a business change. A Fernet-encrypted SQLite journal stores the request identity before dispatch. Retries reuse the original key. A background worker handles one reminder, optional voice outreach, handoff and unfinished writes. The React desk refreshes every three seconds.

The ops console runs on the simulator when `TMS_API_KEY` is absent. With that key set it shows only that tenant. Setting `ENABLE_EVAL=true` independently enables the exact [evaluation contract](docs/pilot-design.md#fixed-evaluator-interface). Those hooks use the request's TMS key and the configured live origin, even when the desk displays synthetic data.

## Stakeholder checks

- [Review the regression results](docs/stakeholder-checks.md) for multilingual withdrawal, unavailable times, unit corrections and cross-city requests.
- [Configure a brand](docs/runbook.md#brand-settings) with approved actions, languages and greeting tone. Defaults preserve the standard pilot.
- The evaluator is opt-in. Set `ENABLE_EVAL=true` in the ignored local `.env` and include `--env-file .env` in the startup command to test judge requests on loopback. Keep the flag off outside controlled demonstrations and judging.

## Verification

The [local stress results](docs/evaluation.md#local-stress-tests-on-22-december-2026) cover consent, privacy and clean installs. The [second audit](docs/second-audit.md) maps the seven scoring areas to checks and remaining release work. The local [CI workflow](.github/workflows/verify.yml) runs the synthetic suite and checks a judge container with disposable credentials. The private pilot pack stays outside CI.

With the project virtual environment activated and the frontend built, run the following commands. The integration replay skips automatically if the pilot pack is absent. Chrome is used for the browser test on Windows.

```powershell
python -m pytest -q
python -m pytest -q tests/test_field_conversations.py tests/test_mixed_turns.py
python scripts/evaluate.py --suite pilot --min-pct 100
python scripts/evaluate.py --suite challenge --min-pct 100
ruff check app scripts tests
$env:CHROME_CHANNEL='chrome'
npm.cmd --prefix web run test:e2e
```

### Reproduce from committed source

Use CPython 3.11, Git, Node 24 and npm. The following command extracts the current commit into a temporary directory, creates a virtual environment, checks the runtime and test dependency sets, installs the locked web dependencies and builds the frontend. It runs lint, the Python tests and the challenge suite. Add `--browser` for the isolated browser suite on port 8096.

```powershell
$env:CHROME_CHANNEL='chrome'
python scripts/clean_check.py --browser
```

This exercises the **committed** application. Local edits, the pilot archive, Gemini and the hosted TMS are excluded. The full pilot replay runs separately in the project checkout. Dependency downloads may require internet access. Supply `--wheels <directory>` for local Python wheels. The CI job builds and probes the Linux container separately.

The [desk regression guide](docs/desk-checks.md) explains message retries, reporting assumptions and the optional two-browser test with 2,000 synthetic shipments.

The [evaluation report](docs/evaluation.md) covers local regression and simulated write effects. See the [hosted TMS tests](docs/tms-contract.md) and [deployment and incident runbook](docs/runbook.md) before hosting.

## Project docs

- [Submission plan](docs/submission-plan.md) prioritizes the remaining desk, chat, measurement and deployment work.
- [Discovery note](docs/discovery.md) covers users, workflow, scope and four-week success measures.
- [Pilot evidence](docs/pilot-research.md) profiles all 2,000 NDRs and 300 labeled conversations and identifies gaps to test.
- [System design](docs/pilot-design.md) defines the evaluator contract, operator experience, failure handling and cost model.
- [Five-day implementation plan](docs/superpowers/plans/2026-12-21-ndr-rescue.md) lists daily deliverables and release tests.

## Reproduce the pilot profile

Download `dellivery_pack_v1.zip` from the [competition release](https://github.com/neeraj0786/aiopen-r2-datasets/releases/tag/dellivery-v1) into the ignored `.local/` directory. With Python 3.11, run from the repository root.

```sh
python scripts/profile_pilot.py
```

The script verifies the archive digest and prints aggregate JSON. It requires no GitHub login, TMS key or Python packages. Keep archives, extracted data, secrets and raw transcripts out of Git.
