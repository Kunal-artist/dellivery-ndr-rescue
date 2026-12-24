# Dellivery NDR Rescue

Recover a failed cash-on-delivery shipment through a multilingual chat. The customer can choose another delivery window, correct an address, switch to prepaid or confirm a return. An operator can take over, send a quick reply or write a delivery clarification, and see exactly what the transport system recorded.

**[Quick start](#quick-start) · [Architecture](#architecture) · [Evaluation API](#evaluation-api) · [Testing](#testing) · [Deployment](docs/release.md) · [Discovery](docs/discovery.md)**

![The simulator showing the case inbox, customer chat and shipment history side by side](docs/images/desk.png)

*Operator desk with synthetic shipments. The pilot runs locally without paid services. Public deployment is pending.*

## Try a recovery

1. Choose **New case** and select **Cash unavailable**. Open the customer view using the link beside **Take over**.
2. Send **UPI link bhej do**. Check the proposed payment change in the conversation. The shipment should still be unchanged.
3. Reply **Haan**. Inspect the shipment timeline for the verified prepaid update. The simulator never charges a card or sends a payment link.
4. In a fresh case, propose a retry, change the time, then send **STOP**. A later “yes” cannot approve the old proposal. Check the timeline for the opt-out.

The chat follows English, Hinglish, Hindi and Tamil. **Activity** shows outcomes and resolution times. A rescue counts a verified recovery instruction. Actual delivery success and RTO reduction need subsequent shipment events.

## Quick start

Install **Python 3.11** and **Node.js 24** with npm. From the repository root in PowerShell, run the following.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
npm.cmd --prefix web ci
npm.cmd --prefix web run build
python -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8062 --no-access-log
```

On macOS or Linux, activate with `source .venv/bin/activate` and use `npm` in place of `npm.cmd`. Open the [operator desk](http://127.0.0.1:8062/) or check [service health](http://127.0.0.1:8062/healthz). A fresh checkout starts with a simulated transport system and stores local state under `.local/`.

### Optional integrations

Copy [`.env.example`](.env.example) to `.env` only if no local file exists. Append `--env-file .env` to the startup command. Keep credentials server-side.

| Setting | Effect |
| --- | --- |
| `GEMINI_API_KEY` | Enables optional interpretation of ambiguous turns. The default ceiling is 20 attempts per rolling 24 hours per data directory. |
| `TMS_API_KEY` | Replaces the simulated desk with a polling tenant. Authorized customer outcomes can now write to that tenant. |
| `ENABLE_EVAL=true` | Enables the two judge routes. Each conversation uses the supplied sandbox key independently of the desk. |
| `DATA_KEY`, `OPS_TOKEN` | Hosted services require a stable Fernet key and a separate, random operator token. See the [runbook](docs/runbook.md). |
| `BRAND_POLICIES` | Controls supported languages, tone and permitted actions [per brand](docs/runbook.md#brand-settings). |

## Architecture

```mermaid
flowchart LR
    TMS[Transport system] -->|Poll open NDRs| W[FastAPI workflow]
    Judge[Evaluation API] --> W
    W <-->|Propose and confirm| Chat[Customer web chat]
    W <-->|Ambiguous turns only| Model[Optional Gemini]
    W <-->|Cases and pending writes| DB[(SQLite journal)]
    W -->|Idempotent write and verification| TMS
    Ops[React operator desk] <-->|Timeline and takeover| W
```

- **Conversation control** · The [dialogue engine](app/dialogue.py) checks intent, dates, serviceability, policy and consent. Gemini receives a restricted projection and returns structured hints. The application owns replies and write authorization.
- **Delivery reliability** · The [TMS client](app/tms.py) handles pagination, per-key rate limits, backoff and response loss. The [workflow](app/workflow.py) journals operations before dispatch and reuses the same idempotency key on retry.
- **Human review** · Disputed payments, conflicting addresses and unsupported requests go to ops. Takeover pauses automation. A single reminder and optional [voice follow-up](docs/bonus.md) handle silence.
- **Privacy** · Case payloads are encrypted at rest. Address collection stays local. Customer links grant access to one chat for 24 hours. Treat links as confidential.

## Evaluation API

Enable only for controlled judging. These endpoints accept a real sandbox credential even when the desk displays synthetic cases. Send JSON to the following paths.

| Method and path | Request | Response |
| --- | --- | --- |
| `POST /api/eval/conversations` | `{"awb":"<shipment>","tms_api_key":"<sandbox key>"}` | `{"conversation_id":"<id>","messages":[{"text":"…"}]}` |
| `POST /api/eval/conversations/{id}/messages` | `{"text":"kal shaam ko aana"}` | `{"messages":[{"text":"…"}]}` |

The second request waits for the turn and any required write-back. Replies may be empty after closure or opt-out. See the [sandbox contract](docs/tms-contract.md) for limits and verification evidence.

## Testing

Run these commands in the activated environment after building the frontend.

```sh
ruff check app scripts tests
ruff format --line-length 100 --check app scripts tests
python -m pytest -q
python scripts/evaluate.py --suite challenge --min-pct 100
python -m scripts.blind_replay
python -m scripts.blind_replay --recorded
```

For browser tests, run `npx playwright install chromium` from `web/`, then `npm run test:e2e` there. On Windows with Chrome installed, set `$env:CHROME_CHANNEL='chrome'` instead of installing Chromium.

| Evidence | What it checks |
| --- | --- |
| [Pilot replay](docs/evaluation.md) | 300 labeled conversations with 130 distinct sequences. Download the [original ZIP](https://github.com/neeraj0786/aiopen-r2-datasets/releases/download/dellivery-v1/dellivery_pack_v1.zip) to `.local/dellivery_pack_v1.zip` and run `python scripts/evaluate.py --suite pilot --min-pct 100`. The loader checks SHA-256. |
| [Challenge scenarios](tests/challenge.jsonl) | 40 additional conversations covering changes of mind, escalation and unsafe requests. |
| [Stress report](docs/december-stress.md) | 119 synthetic conversations with lost write acknowledgements, repeated approvals and 20 recorded provider outcomes. |
| [Browser checks](docs/desk-checks.md) | Mobile chat, human takeover, inbox refresh, voice controls and reporting. |

Repeated input variations run as labeled subtests. A fresh checkout skips the pilot integration replay until the archive is present. The remaining suites need no Gemini quota, phone call or live TMS tenant.

## Delivery and operating limits

[GitHub Actions](.github/workflows/verify.yml) checks repository history, dependencies, formatting, application behavior, browser flows and the Docker image. A push to `main` also checks the pilot archive. If the organizer’s link returns 404, CI reports the missing replay and blocks configured releases. Deployment requires explicit configuration. See the [release guide](docs/release.md) for the CI gates, hosting choices and rollback.

This pilot uses one application process and a persistent writable volume. Restarting with ephemeral storage can lose opt-outs, quota reservations and unfinished work. The customer channel is a WhatsApp-style web chat. Carrier calls require a separately configured trial. Review [operator access, retention and incident handling](docs/runbook.md) before handling real customer data.
