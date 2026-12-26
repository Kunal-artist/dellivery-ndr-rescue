# Dellivery NDR Rescue

Recover a failed cash-on-delivery shipment through a multilingual chat. The customer can choose another delivery window, correct an address, switch to prepaid or confirm a return. An operator can take over, send a quick reply or write a delivery clarification, and see exactly what the transport system recorded.

**[Open live demo](https://dellivery-ndr-rescue-production-d0a8cca5.up.railway.app/) · [Try Telegram](#try-telegram) · [Voice settings](https://dellivery-ndr-rescue-production-d0a8cca5.up.railway.app/settings) · [Quick start](#quick-start) · [Architecture](ARCHITECTURE.md) · [Evaluation API](#evaluation-api) · [Verify sandbox writes](docs/tms-contract.md#reproduce-the-live-check) · [Testing](#testing) · [Deployment](docs/release.md) · [Discovery](docs/discovery.md) · [Two-page PDF](docs/discovery.pdf)**

![The simulator showing the case inbox, customer chat and shipment history side by side](docs/images/desk.png)

## Try Telegram

1. Open the [live desk](https://dellivery-ndr-rescue-production-d0a8cca5.up.railway.app/) and choose **Try Telegram** <img src="web/src/telegram.svg" width="17" alt="Telegram logo"> in the header. On mobile, look for the blue paper plane.
2. Choose **Cash unavailable → Create case and link → Open Telegram**. Press **Start** within five minutes. A new invitation switches the bot to that shipment.
3. Send **UPI link bhej do**. Check the proposed change on the desk, then confirm with **हाँ, लिंक भेज दो**. Telegram replies are marked in the timeline. The demo records one simulated prepaid change and never collects money.

Use fictional details. Start from the desk so the bot can identify the shipment. Never share the private link. Send `/unlink` to disconnect or `STOP` to opt out. See [pairing and privacy](docs/bonus.md#telegram-demo).

## Test voice

The desk's **Demo voice call** rings the browser in English, Hinglish, Hindi or Tamil. It needs no account. To test the provider, open the **Settings** gear or [Twilio Voice settings](https://dellivery-ndr-rescue-production-d0a8cca5.up.railway.app/settings).

- **API simulation** uses your own [Twilio test credentials](https://www.twilio.com/docs/iam/test-credentials) and fixed numbers. No phone rings. Some accounts lack test credentials.
- **Trial call** requires a dedicated active trial, a Twilio caller number and your own verified phone. You must consent before requesting a real 30-second maximum reminder. Trial minutes and regional restrictions apply.

The settings page sends requests directly from your browser to Twilio. The desk receives no credentials or phone numbers from this form. Use a trusted device, decline password saving and never enter production credentials. A provider receipt confirms acceptance only. Check your phone or Twilio log for delivery. [Voice testing details](docs/bonus.md#voice-settings)

## Test logins

**[Open the rescue inbox](https://dellivery-ndr-rescue-production-d0a8cca5.up.railway.app/)** in an incognito window. No sign-in, password or setup is required. The desk starts with 16 synthetic cases. Use the circular arrow at the top right and choose **Restart demo** to discard your changes and invalidate your chat links. Use fictional details only.

| Who | How to access |
| --- | --- |
| Reviewer | Open the live demo. Use **New case** to try the customer and operator sides. An independent browser session gets a separate workspace. |
| Customer | Select **Open customer chat** beside **Take over**. This private link opens one conversation. On a new case, an optional [Telegram bot](docs/bonus.md#telegram-demo) can continue the same chat. |
| Automated judge | Use the [two evaluation endpoints](#evaluation-api) with an AWB and your own sandbox key. No desk login is needed. |
| Authorized operator | The deployment owner can use `/operator` with the server-configured `OPS_TOKEN`. The public demo has the same simulator controls. |

Refresh keeps the demo in the current tab. It expires after 30 minutes without requests, two hours in total, or a service restart. While the page is open, polling counts as activity.

## Try a recovery

1. Choose **New case** and select **Cash unavailable**. Open the customer view using the link beside **Take over**.
2. Send **UPI link bhej do**. Check the proposed payment change in the conversation. The shipment should still be unchanged.
3. Reply **Haan**. Inspect the shipment timeline for the verified prepaid update. The simulator never charges a card or sends a payment link.
4. In a fresh case, propose a retry, change the time, then send **STOP**. A later “yes” cannot approve the old proposal. Check the timeline for the opt-out.

The chat follows English, Hinglish, Hindi and Tamil. **Activity** shows outcomes and resolution times. A rescue counts a verified recovery instruction. Actual delivery success and RTO reduction need subsequent shipment events.

## Feature status

| Capability | Available today | Boundary |
| --- | --- | --- |
| NDR intake and write-back | Paginated polling, retry, backoff and a durable operation journal for the sandbox | The public demo uses a private simulator. Evaluation requests go to the hosted TMS. |
| Conversation | English, Hinglish, Hindi and Tamil, corrections, confirmations, STOP and escalation | Browser chat with reviewed replies. No WhatsApp account required. |
| Recovery | Retry slot, address and landmark, prepaid request, return and opt-out | A prepaid request records link issuance. It cannot prove payment. |
| Operations | Search, filters, timeline, manual replies, reporting and editable cost assumptions | A disputed completed instruction goes to dispatch for verification. |
| Coverage and voice | PIN checks, one reminder and multilingual in-browser voice with keypad | Demo PINs are fixtures. The browser demo never dials a phone. A manual carrier test in Settings requires the reviewer's own Twilio trial and consent. |
| Brand settings | Per-brand tone, language and action restrictions on configured desks and evaluator | Guest sessions use the standard policy and local language processing. |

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
| `PUBLIC_DEMO` | Defaults to the evaluation flag. Requires an operator token and a simulated desk. Set `false` to require login on the root page. |
| `ENABLE_EVAL=true` | Enables the two judge routes. Each conversation uses the supplied sandbox key independently of the desk. |
| `DATA_KEY`, `OPS_TOKEN` | Hosted services require a stable Fernet key and a separate, random operator token. See the [runbook](docs/runbook.md). |
| `BRAND_POLICIES` | Controls supported languages, tone and permitted actions [per brand](docs/runbook.md#brand-settings). |

To reproduce public access locally, set `PUBLIC_DEMO=true` with a private, random `OPS_TOKEN` of at least 16 characters. Leave `TMS_API_KEY` blank. The default loopback setup without a token is a single local desk.

## Architecture

See [ARCHITECTURE.md](ARCHITECTURE.md) for the data model, failure handling, session boundaries and trade-offs.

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
- **Privacy** · Case payloads are encrypted at rest. Address collection stays local. Customer links grant access to one chat for up to 24 hours. Expiring a demo invalidates its links sooner. Treat links as confidential.

## Evaluation API

Enable only for controlled judging. These endpoints accept a real sandbox credential even when the desk displays synthetic cases. Send JSON to the following paths.

| Method and path | Request | Response |
| --- | --- | --- |
| `POST /api/eval/conversations` | `{"awb":"<shipment>","tms_api_key":"<sandbox key>"}` | `{"conversation_id":"<id>","messages":[{"text":"…"}]}` |
| `POST /api/eval/conversations/{id}/messages` | `{"text":"kal shaam ko aana"}` | `{"messages":[{"text":"…"}]}` |

The second request waits for the turn and any required write-back. A sandbox authentication or access rejection at startup returns HTTP 401 or 403. Replies may be empty after closure or opt-out. See the [sandbox contract](docs/tms-contract.md) for limits and verification evidence.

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

For browser tests, run `npx playwright install chromium` from `web/`, then `npm run test:e2e` there. Run `npm run test:e2e -- --config guest.config.ts` from the same directory for the two-browser incognito test. On Windows with Chrome installed, set `$env:CHROME_CHANNEL='chrome'` instead of installing Chromium.

| Evidence | What it checks |
| --- | --- |
| [Pilot replay](docs/evaluation.md) | [300 anonymous row results](docs/pilot-results.csv) covering 130 distinct sequences. Download the [original ZIP](https://github.com/neeraj0786/aiopen-r2-datasets/releases/download/dellivery-v1/dellivery_pack_v1.zip) to `.local/dellivery_pack_v1.zip` and run `python scripts/evaluate.py --suite pilot --min-pct 100`. The loader checks SHA-256. |
| [Challenge scenarios](tests/challenge.jsonl) | 40 additional conversations covering changes of mind, escalation and unsafe requests. |
| [Stress report](docs/december-stress.md) | 119 synthetic conversations with lost write acknowledgements, repeated approvals and 20 recorded provider outcomes. |
| [Browser checks](docs/desk-checks.md) | Mobile chat, human takeover, inbox refresh, voice controls and reporting. |

Repeated input variations run as labeled subtests. A fresh checkout skips the pilot integration replay until the archive is present. The remaining suites need no Gemini quota, phone call or live TMS tenant.

To check real sandbox writes separately, follow the [disposable tenant walkthrough](docs/tms-contract.md#reproduce-the-live-check). It includes a Railway check and a local fault test against the same remote sandbox. Neither requires the project owner’s credentials.

## AI usage log

| Period | Tool and task | Verification |
| --- | --- | --- |
| Dec 21–22, 2026 | Codex assisted with scoping, Python and React implementation, local dialogue rules and integration tests. Gemini was used for optional structured intent hints. | Checked sandbox receipts, replayed labeled conversations and exercised dropped responses. |
| Dec 23 | Codex helped construct synthetic stress cases and diagnose failures. The [Gemini experiment](docs/december-stress.md) used 20 live probes. | Recorded hints are replayable offline. Cases targeted corrections, ambiguity and unsafe instructions. |
| Dec 24–25 | Codex helped fix multilingual approvals and operator handoff, implement disposable demo desks, update documentation and run release checks. | Tested separate browser sessions, consent, opt-out, deployment protections and TMS timelines. |
| Dec 26 | Codex assisted with external audit follow-up. | Added multilingual confirmation and operator handback regressions, read back the corrected landmark and checked lost-response recovery against the organizer sandbox. |
| Dec 26 | Codex assisted with optional Telegram pairing, deployment and submission checks. | Verified Telegram pairing and a prepaid demo on a real device. Tested trial-call consent, credential isolation and uncertain responses with intercepted Twilio requests. |

At runtime, Gemini is optional. The public demo never calls it. On configured desks the classifier receives a restricted, masked vocabulary. Application code decides whether to ask for consent and whether to write. See the [privacy and quota controls](docs/runbook.md#gemini).

## Delivery and operating limits

[GitHub Actions](.github/workflows/verify.yml) checks repository history, dependencies, formatting, application behavior, browser flows and the Docker image. A push to `main` also checks the pilot archive. If the organizer’s link returns 404, CI reports the missing replay and blocks configured releases. Railway watches the main branch and waits for CI. The separate Render deployment job is optional. See the [release guide](docs/release.md) for the CI gates, hosting choices and rollback.

This pilot uses one application process and a persistent writable volume. Restarting with ephemeral storage can lose opt-outs, quota reservations and unfinished work. Customers use web chat or an opt-in Telegram demo. Settings tests are independent of the optional server-side reminder for one approved trial device. Review [operator access, retention and incident handling](docs/runbook.md) before handling real customer data.
