# Operating the game scanner

Production runs one private Render Workflow task for each reserved batch. The platform sends a reservation UUID. The task reads queued Git objects from PostgreSQL and registered uploads from private R2, inspects their bytes on loopback, records revision decisions in PostgreSQL and returns a count. Game contents and player notes stay out of task arguments, results and external scanning services.

## Production setup

Choose the row for the installation you operate.

| Installation | Blueprint and branch | Platform service | `SAFETY_WORKFLOW_TASK` |
| --- | --- | --- | --- |
| Your own workshop | `deploy/render.example.yaml` in your MonheganAI checkout, on the branch you deploy | `workshop-platform` | `workshop-scans/scan_batch` |
| The live MonheganAI arcade | `render.yaml` in VibeArcade, on `codex/production-arcade` | `monheganai-arcade` | `monheganai-scans/scan_batch` |

1. In your Render workspace, create a key with **Run workflow tasks → Run** and set it as `RENDER_API_KEY` on the platform service. The maintenance cron inherits that key. Configure the scanner’s separate sandbox credential as described below. [Render API key permissions](https://render.com/docs/api-keys#run-workflow-tasks)
2. Sync the Blueprint. Production defaults to `SCAN_MODE=workflow`. If you renamed the workflow, set `SAFETY_WORKFLOW_TASK` on the platform and maintenance cron to `<workflow-slug>/scan_batch`. The Blueprint connects the scanner to the database and private R2 bucket and gives it its own Django secret.
3. Open the workflow’s latest version and confirm `scan_batch` is registered. After a scanner update, verify a task completes and read the revision’s decision in the workshop before rolling out the game host.

Each task uses 2 CPUs and 4 GB of RAM, with a five-minute timeout and zero automatic retries. At $0.40 per hour, five minutes cost about $0.0334. The default platform allowance is 45,000 seconds per UTC calendar month, about $5 of task compute. Each dispatch reserves the full five minutes. When the batch finishes, the platform keeps the time from reservation to finish, with a 45-second floor, and returns the rest to the allowance. A batch that never reports back keeps its whole reservation. `SCAN_MONTHLY_SECONDS` controls this allowance. Render charges for other services, bandwidth, and retention separately. Manually triggered runs are additional billable runs. [Workflow pricing](https://render.com/docs/workflows-limits)

The workflow build checks the SHA-256 of the official ClamAV Linux package and downloads its signed signature databases. Each task uses FreshClam to check for updates before starting a loopback-only daemon. If the update or daemon startup fails, inspect the workflow log, restore connectivity to the signature mirror and retry the revision. When ClamAV publishes an LTS security update, update the pinned version and vendor package digest in `backend/scan_workflow.py`, rebuild the workflow and verify the new scan receipts.

## Isolated browser and moderation

The live Blueprint supplies `RENDER_WORKSPACE_ID`. For your own installation, enter your workspace ID in the scanner workflow’s environment. In the scanner workflow’s environment, set `RENDER_API_KEY` to a separate key with **Sandbox lifecycle and snapshots → Read & write** and **Sandbox execution and file transfer → Execute**. These permissions apply across sandboxes in that workspace. Leave every other permission clear. [Render key permissions](https://render.com/docs/api-keys#sandboxes) The workflow build runs `inspection/prepare.py --render`. It imports the digest-pinned upstream Playwright image into a dedicated group without a shared environment. Before the workflow registers, a disposable VM opens a bundled test page. This one readiness VM per workflow build is billed separately from publisher inspections. The workflow transfers the repository’s inspection scripts and the sealed candidate directly into each VM. Both supplied Blueprints place the workflow in Virginia. The sandbox group defaults to Oregon. Set `BROWSER_SANDBOX_REGION` when provisioning a new group in another supported region. Each VM denies outbound networking and expires after 120 seconds. Database credentials, platform secrets and object-storage keys belong outside the VM.

Set `MODERATION_EMAIL` on the platform to an inbox the operator monitors. Verify delivery and use the [release operations guide](release-operations.md) for origin review, incident handling and recovery. Deploy migrations before invoking the new scan task. Confirm a successful browser receipt for the current published games before updating the game host. Keep the last working deployment available if checks fail.

Browser VM compute is separate from the workflow allowance. The default allowance is 45,000 seconds per UTC calendar month. `BROWSER_MONTHLY_SECONDS` reserves the whole 120-second VM lifetime before each paid launch and returns the unused part, above a 30-second floor, after a clean shutdown. A signature refresh of bytes that already passed the browser under the current policy repeats only the byte scan. Approved checkpoints keep serving their sealed bytes during a refresh and are rescanned weekly, as published releases are. A detection takes the revision down. The brief offline page load can detect a missing script, unexpected navigation, popup or download on startup. Behavior that needs player interaction, time or an external service can escape this check.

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
