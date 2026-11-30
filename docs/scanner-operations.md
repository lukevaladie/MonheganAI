# Operating the game scanner

Production runs one private Render Workflow task for each reserved batch. The platform sends a reservation UUID. The task reads queued Git objects from PostgreSQL and registered uploads from private R2, inspects their bytes on loopback, records revision decisions in PostgreSQL and returns a count. Game contents and player notes stay out of task arguments, results and external scanning services.

## Production setup

1. Configure the dispatcher and scanner credentials described below, then sync the existing MonheganAI Blueprint on `codex/production-arcade`. The `monheganai-scans` workflow uses the same Virginia region as the two web services. Open its latest version and confirm that `scan_batch` registered.
2. In the Render account settings, create a key for the production workspace. Select **Run workflow tasks → Run**. Put the value in the **Environment** settings for **monheganai-arcade** as `RENDER_API_KEY`. The maintenance cron inherits this task-only key. The game host needs no Render API key. [Render API key permissions](https://render.com/docs/api-keys#run-workflow-tasks)
3. The platform uses `monheganai-scans/scan_batch` by default. Set `SAFETY_WORKFLOW_TASK` on the platform if the workflow has a different slug. Production uses `SCAN_MODE=workflow` by default. The Blueprint supplies database and R2 access to the worker. Its independent Django secret has no authority over platform sessions.
4. Changes to the backend or Blueprint release a new workflow version from the production branch. Confirm the new version is ready before deploying the game host. Check the task run result, then read the revision's actual decision in the workspace.

Each task uses 2 CPUs and 4 GB of RAM, with a five-minute timeout and zero automatic retries. At $0.40 per hour, five minutes cost about $0.0334. The default platform allowance is 45,000 reserved seconds per UTC calendar month, or at most 150 full batches and about $5 of task compute. `SCAN_MONTHLY_SECONDS` controls this allowance. Render charges for other services, bandwidth, and retention separately. Manually triggered runs are additional billable runs. [Workflow pricing](https://render.com/docs/workflows-limits)

The workflow build checks the SHA-256 of the official ClamAV Linux package and downloads its signed signature databases. Each task uses FreshClam to check for updates before starting a loopback-only daemon. If the update or daemon startup fails, inspect the workflow log, restore connectivity to the signature mirror and retry the revision. When ClamAV publishes an LTS security update, update the pinned version and vendor package digest in `backend/scan_workflow.py`, rebuild the workflow and verify the new scan receipts.

## Isolated browser and moderation

The production Blueprint supplies `RENDER_WORKSPACE_ID`. Set it to your own workspace ID for another installation. In the scanner workflow’s environment, set `RENDER_API_KEY` to a separate key with **Sandbox lifecycle and snapshots → Read & write** and **Sandbox execution and file transfer → Execute**. These permissions apply across sandboxes in that workspace. Leave every other permission clear. [Render key permissions](https://render.com/docs/api-keys#sandboxes) The workflow build runs `inspection/prepare.py --render`. It imports the digest-pinned upstream Playwright image into a dedicated group without a shared environment. Before the workflow registers, a disposable VM opens a bundled test page. This one readiness VM per workflow build is billed separately from publisher inspections. Private inspection scripts are bundled from the repository and transferred directly into each VM alongside the sealed candidate. The scan workflow runs in Virginia and transfers the sealed candidate to a disposable Render sandbox in Oregon. The provider currently offers Oregon for this workspace’s sandboxes. Set `BROWSER_SANDBOX_REGION` when provisioning a new group in another supported region. Each VM denies outbound networking and expires after 120 seconds. Database credentials, platform secrets and object-storage keys belong outside the VM.

Set `MODERATION_EMAIL` on the platform to an inbox the operator monitors. Verify delivery and use the [release operations guide](release-operations.md) for origin review, incident handling and recovery. Deploy migrations before invoking the new scan task. Confirm a successful browser receipt for the current published games before updating the game host. Keep the last working deployment available if checks fail.

Browser VM compute is separate from the workflow allowance. The default allowance of 45,000 seconds covers 375 reservations of 120 seconds per UTC calendar month. `BROWSER_MONTHLY_SECONDS` reserves the whole VM lifetime before each paid launch. The brief offline page load can detect a missing script, unexpected navigation, popup or download on startup. Behavior that needs player interaction, time or an external service can escape this check.

## Local verification

Build the browser image with `docker build -t monhegan-inspector:1 inspection` and set `BROWSER_CHECK_MODE=docker` on a local inline scanner to exercise Chromium. The development fallback skips the browser and never records a browser pass.

For ordinary local creation, start the official ClamAV container and wait until `docker exec monhegan-clamav clamdscan --version` reports an engine and signature version. The platform's development settings use `127.0.0.1:3310` for inline inspection.

```sh
docker run -d --rm --name monhegan-clamav -p 127.0.0.1:3310:3310 clamav/clamav:1.4
```

To exercise the workflow itself, use the Render CLI, the project Python dependencies and a disposable database on x86-64 Linux. Set `DATABASE_URL` and `DEBUG=1` in the shell and apply migrations. The worker build needs `curl` and `dpkg-deb`. Use a separate port if the local daemon is already running.

```sh
python backend/scan_workflow.py --install
CLAMD_PORT=13311 render workflows dev -- python backend/scan_workflow.py
```

Run the platform against that database with `SCAN_MODE=workflow`, `RENDER_USE_LOCAL_DEV=true` and `SAFETY_WORKFLOW_TASK=scan_batch`. Send a game as usual. Use `render workflows tasks list --local` to inspect registration and the local task run history to confirm completion. A normal game should produce a signature version, file and asset counts, and a browser-rule result. An otherwise playable checkpoint containing a separate EICAR test file should produce a flagged revision. [Local workflow development](https://render.com/docs/workflows-local-development)
