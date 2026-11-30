"""Submit a paid scan only after the platform has reserved its compute budget."""
import os

from render import Render
from render.client.errors import ClientError


class DispatchRejected(Exception):
    """Render confirmed the task was not accepted or no request was sent."""


def start_batch(reservation_id):
    reservation = str(reservation_id)
    task = os.getenv("SAFETY_WORKFLOW_TASK", "monheganai-scans/scan_batch")
    token = os.getenv("RENDER_API_KEY", "").strip()
    if not token and os.getenv("RENDER_USE_LOCAL_DEV", "").lower() != "true":
        raise DispatchRejected("Set RENDER_API_KEY on the arcade service and deploy it before retrying.")
    client = Render(token=token or None)
    with client.client.internal.get_httpx_client() as transport:
        transport.timeout = 10.0
        try:
            run = client.workflows.start_task(task, [reservation], idempotency_key=reservation)
        except ClientError as exc:
            code = exc.status_code
            hint = {
                401: "Check the arcade service's Render API key.",
                403: "Check that the key can run workflow tasks in this workspace.",
                404: "Check the workspace, workflow slug and registered task name.",
                429: "Wait for the Render request limit to reset, then retry.",
            }.get(code, "Check the workflow task configuration and retry.")
            raise DispatchRejected(f"Render rejected the scan request (HTTP {code}). {hint}") from None
        return run.id
