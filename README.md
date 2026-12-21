# Dellivery NDR Rescue

A five-day pilot to help customers fix failed COD deliveries in English, Hinglish, Hindi and Tamil, with a verifiable instruction for the courier and a human desk for exceptions.

**Current status** — Local pilot with a working simulator, chat, desk, persistence, scheduler and opt-in evaluation routes. The [sandbox](https://d1koyi9gmfyw6w.cloudfront.net/) still failed DNS checks on 21 December 2026. The adapter's [wire format](docs/tms-contract.md) is provisional. Live integration and public deployment remain unverified.

## Run locally

Use Python 3.11 and Node 24. From the root in PowerShell, run the following commands.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
npm.cmd --prefix web ci
npm.cmd --prefix web run build
.\.venv\Scripts\python.exe -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8062 --no-access-log
```

Open [the desk](http://127.0.0.1:8062/). No account or model key is needed for loopback simulation. Synthetic cases, a local encryption key and the SQLite databases live in the ignored `.local/` directory. Use a fresh `RESCUE_HOME` for a new demo. To configure the service, copy `.env.example` to `.env` and add `--env-file .env` to the server command.

### Try a delivery

1. Select **New case**, choose **Cash unavailable**, then start a conversation. Click the external-link icon beside **Take over** for the customer's view. The link grants access to one chat for 24 hours. Keep it private.
2. Enter “UPI link bhej do” and check that the desk shows a proposal. Confirm with “Haan”. Look for the verified prepaid action in the timeline. The simulator never charges a customer or sends an actual payment link.
3. Start an address case. Try “Flat 12, Garden Road, near Library, pin 999999” followed by “560001”. Confirm the corrected details. The simulator uses test PINs. Geographic serviceability requires the live TMS.
4. Take over another chat, pick a localized approved reply and hand it back. Only the human can reply during takeover. Handback discards pending proposals. Send STOP to observe suppression.

## How it works

An HTTPX adapter polls a configured tenant and shares its rolling rate budget with interactive reads, checks and writes. A FastAPI service routes events through the same workflow used by the chat and the two evaluator hooks. Local multilingual parsing and a small character n-gram nearest-example classifier propose actions. Only explicit confirmation can authorize a business change. A Fernet-encrypted SQLite journal stores the request identity before dispatch. Retries reuse the original key. A background worker handles one reminder, handoff and unfinished writes. The React desk refreshes every three seconds.

The ops console runs on the simulator when `TMS_API_KEY` is absent. With that key set it shows only that tenant. Setting `ENABLE_EVAL=true` independently enables the exact [evaluation contract](docs/pilot-design.md#fixed-evaluator-interface). Those hooks use the request's TMS key and the configured live origin, even when the desk displays synthetic data.

## Verification

With the project virtual environment activated and the frontend built, run the following commands. The integration replay skips automatically if the pilot pack is absent. Chrome is used for the browser test on Windows.

```powershell
python -m pytest -q
python scripts/evaluate.py --suite pilot --min-pct 95
python scripts/evaluate.py --suite challenge
ruff check app scripts tests
$env:CHROME_CHANNEL='chrome'
npm.cmd --prefix web run test:e2e
```

The [evaluation report](docs/evaluation.md) separates local regression scores, simulated write effects and unverified live outcomes. See the [deployment and incident runbook](docs/runbook.md) before hosting.

## Project docs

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
