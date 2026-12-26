# Release guide

The repository contains a [GitHub Actions workflow](../.github/workflows/verify.yml). It has no deployment destination by default. Use one delivery path per environment to avoid starting two releases for one commit.

## Before making the repository public

Run the following in the activated development environment with Git, [Gitleaks 8.30.1](https://github.com/gitleaks/gitleaks/releases/tag/v8.30.1) and [Actionlint 1.7.12](https://github.com/rhysd/actionlint/releases/tag/v1.7.12) on PATH.

```sh
git status --short --branch
python scripts/check_public.py
gitleaks git --redact=100 --log-opts="--all --full-history" .
actionlint
python scripts/clean_check.py
```

The path check covers the index and historical filenames, including removed files. Gitleaks scans committed data. Run both again after the last commit. If a real secret is found, stop publication, revoke it and review the history before pushing. Removing the latest copy leaves older commits intact. Keep local env files, database backups, logs, real customer exports, chat links and the pilot ZIP outside Git.

## Required checks

Apply branch protection to `main` after the workflow first runs. Require the following three checks. Keep the deployment job optional.

| Check | Failure conditions |
| --- | --- |
| History and dependency audit | Secret or forbidden path in fetched history, invalid workflow, known Python advisory, high or critical npm advisory |
| Application and browser tests | Invalid dependencies, lint or formatting error, failed build, regression, challenge mismatch, or browser failure |
| Container and judge contract | Image build failure, privileged runtime, unwritable storage, public desk, missing assets or broken evaluator routes |

Pushes to `main` attempt to fetch the organizer's v1 pilot archive and validate its SHA-256 before replay. If the original URL returns 404 and no delivery target is set, CI warns and runs the synthetic suites. The pilot result is unavailable in that run. A configured target requires the archive. If the organizer moves the release, set the repository variable `PILOT_PACK_URL` to the approved public HTTPS location of the identical ZIP. Never place credentials in that URL. A bad checksum always fails. Pull requests use synthetic scenarios. The workflow has read-only contents permission. Actions are pinned to commit IDs. Scanner downloads are checked against pinned digests. Review upstream updates and digests together. No Gemini, Twilio, TMS or operator credentials belong in CI.

## Host setup

Use the root Dockerfile with one process and one replica. Mount a persistent volume at `/data` and confirm the application UID and GID `10001:10001` can create and reopen SQLite files there. The image sets `RESCUE_HOSTED=true`. Keep it enabled. Configure the independent `DATA_KEY` and `OPS_TOKEN` secrets in the host as described in the [runbook](runbook.md#release-gates). Preserve the encryption key across releases. Leave `TMS_API_KEY` blank for the simulator and set `ENABLE_EVAL=true` only during a controlled judge run.

**Railway with a volume** is the first option to evaluate for this SQLite build. Check plan eligibility and the available credit in the account. Connect the repository to a service using [railway.toml](../railway.toml), choose `main`, and enable [Wait for CI](https://docs.railway.com/deployments/github-autodeploys) before enabling automatic releases. Set the repository variable `DEPLOY_TARGET` to `railway` to require the complete pilot check without triggering Render. Railway waits for GitHub workflows, so a step in the same workflow must not wait for Railway. Its health gate uses `/healthz`. Run the post-release checks below separately. Check [volume permissions](https://docs.railway.com/volumes) before deployment. Mount the service volume at `/data`, set `RESCUE_HOME=/data` and `RAILWAY_RUN_UID=0`, and keep the Docker start command. The launcher accepts root startup only with the expected mount, prepares that directory, and drops privileges to UID and GID 10001 before starting the web server.

**Render with a persistent disk** supports the optional explicit delivery job. [Render Free](https://render.com/docs/free) discards local state on restart and cannot attach a disk. Reserve it for disposable demonstrations.

1. Link a Docker web service to `main`, attach the disk and disable Render's own automatic deploys. Configure the same host secrets and health path.
2. Create a GitHub environment named `production`. Restrict deployment to `main` and use required reviewers if available.
3. In that environment, set secret `RENDER_DEPLOY_HOOK_URL` to the original [Render deploy hook](https://render.com/docs/deploy-hooks) and variable `RESCUE_URL` to the public HTTPS origin without a path. Set `EXPECT_EVAL` to `true` only when the host enables the judge hooks. It defaults to `false`.
4. Set the **repository variable** `DEPLOY_TARGET` to `render` last. The next successful push to `main` can deploy. Remove this variable to disable delivery.

The job checks the current branch head, requests the exact tested commit once, waits for [RENDER_GIT_COMMIT](https://render.com/docs/environment-variables) on the service and verifies workers, UI assets, access controls and both evaluator routes. A lost deploy response requires an operator to inspect provider status before retrying. A failed post-deploy check flags the run. It does not roll back the service automatically.

## Alternate personal demo host

[alwaysdata Free](https://www.alwaysdata.com/en/pricing/) offers 1 GB of disk and 256 MB of RAM for personal projects. Use the interactive website option, respect the [free account limits](https://help.alwaysdata.com/en/docs/admin-billing/profile/suspension/) and avoid background daemons or artificial traffic. A cold website can delay reminders. The public simulator and evaluation routes must pass the same tests on the new host before changing the submitted URL.

1. From a verified checkout with Git, Python 3.11 and Node installed, run `python -m scripts.pack_host`. The ZIP contains the committed server, pinned dependencies, a freshly built web client, the launcher and the Git revision. The package excludes local data and secrets.
2. Use [SSH or SFTP](https://help.alwaysdata.com/en/docs/web-hosting/remote-access/ssh/) to place the archive at `~/ndr/release.zip`, outside the public web root. For a first installation, run the following as the hosting user.

```sh
umask 077
cd ~/ndr
mkdir current
unzip -q release.zip -d current
PYTHON_VERSION=3.11 python -m venv venv
venv/bin/python -m pip install --no-cache-dir --only-binary=:all: -r current/requirements.txt
venv/bin/python -m pip check
```

3. In **Web → Sites** select [User program](https://help.alwaysdata.com/en/docs/web-hosting/sites/http-servers/user-program/), enable HTTPS and use `/home/ACCOUNT/ndr/current` as working directory. Replace ACCOUNT, HOST and PORT with the actual values from the host. Use `/home/ACCOUNT/ndr/venv/bin/python start.py --host HOST --port PORT`. Keep one worker.
4. The launcher creates private `~/ndr/state/service.env` and databases on first start. Preserve that directory and its encryption key on releases. For updates, stage the ZIP separately and stop the old process before swapping code directories. The demo uses no real customer feed or carrier calls. Add optional integration settings only on the selected host.
5. Set the new `RESCUE_URL`, run the checks below and follow the [sandbox verification](tms-contract.md#reproduce-the-live-check). Verify a cold start, worker status, SQLite persistence, HTTPS and outgoing API access before moving Telegram. Restarting invalidates guest links. A new host has a separate database, so switch before judging begins. Never split an evaluation conversation between hosts.

## Competition availability through January 31, 2027

Keep the submitted root URL, repository and persistent volume in place. Review [Railway usage](https://railway.com/workspace/usage) before the trial ends. Trial credits expire on the time limit even with money remaining. [Railway’s Free plan guide](https://docs.railway.com/pricing/free-plan) describes selecting Free and redeploying when the trial ends. Check plan eligibility and service status in the workspace. Preserve the service, domain, volume and secret values. A plan change or redeploy clears disposable guest sessions.

Set `RESCUE_URL` to the submitted HTTPS origin. Run `python scripts/smoke.py --judge --demo` to check the health, assets, access boundaries, evaluation routes and isolated demo. This creates and immediately revokes a synthetic session. It needs no secret, external shipment or Gemini request. Verify a cold start in a private window after a plan change. An availability check cannot guarantee future uptime.

## Post-release checks and rollback

1. Set `RESCUE_URL` locally to the trusted HTTPS origin. Run `python scripts/smoke.py --protected` for a normal release or `python scripts/smoke.py --judge` for a judge release. Neither command creates a conversation. Confirm the health revision matches the published commit.
2. Use a disposable tenant to confirm a booking and opt out a separate test contact. Restart the service and verify the same records, opt-out and single booking survive. Check the TMS timeline before repeating an uncertain request.
3. Confirm the service wakes within the judge timeout. If it sleeps, reminders and pending requests wait until it is awake.
4. For a failed release, pause delivery, preserve the volume and encryption key, and use the host to redeploy the last verified compatible commit. Recheck health and the pending-operation timeline before restoring traffic. Follow the [incident runbook](runbook.md) for ambiguous writes.

## Local audit scope

The pre-publication review covered tracked files and Git history, local secret matches, pinned dependencies, access controls, hosted startup, simulated write recovery, the frontend build, Playwright and offline deployment tests. The local machine had no Docker runtime. The [delivery workflow](../.github/workflows/verify.yml) checks a disposable volume and the judge contract. Follow the post-release checks above on the actual host. The pilot uses a shared operator token. Real customer rollout also needs individual operator access, retention controls, and an external logging review.
