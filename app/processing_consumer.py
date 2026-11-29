"""Queue consumer for consent-checked GPU image processing jobs."""
import json
import uuid

import httpx

from .cloudflare_d1 import D1Store
from .cloudflare_media_storage import KVPrivateStorage
from .private_media_storage import R2PrivateStorage
from .d1_media_repository import D1MediaRepository
from .d1_processing_job_repository import D1ProcessingJobRepository
from .media_validation import validate_image

def _storage(env):
    r2 = getattr(env, "R2_MEDIA", None)
    if r2 is not None:
        return R2PrivateStorage(r2)
    kv = getattr(env, "MEDIA_KV", None)
    return KVPrivateStorage(kv if kv is not None else env)


VALID_MODES = {"photo", "face", "body", "movement", "full"}
MAX_INPUT_BYTES = 12 * 1024 * 1024


def _body(message):
    body = message.body
    converter = getattr(body, "to_py", None)
    if callable(converter):
        body = converter()
    if isinstance(body, bytes):
        body = body.decode("utf-8", errors="replace")
    if isinstance(body, str):
        try:
            body = json.loads(body)
        except ValueError:
            return None
    return body if isinstance(body, dict) else None


async def process_processing_message(message, env) -> bool:
    """Process one job once. A failed job is terminal and can be safely resubmitted."""
    payload = _body(message)
    if (not payload or payload.get("type") != "processing_job"
            or payload.get("schema_version") != 1
            or not isinstance(payload.get("job_id"), str)):
        message.ack()
        return False

    db = D1Store(env.DB)
    jobs = D1ProcessingJobRepository(env.DB)
    job = await jobs.get_for_worker(payload["job_id"])
    if not job or job["status"] in {"completed", "failed", "cancelled"}:
        message.ack()
        return True
    if job["mode"] not in VALID_MODES or job["status"] != "queued":
        message.ack()
        return False
    if not await jobs.mark_processing(job["id"]):
        message.ack()
        return False

    try:
        base_url = str(getattr(env, "ENGINE_BASE_URL", "") or "").strip().rstrip("/")
        token = str(getattr(env, "ENGINE_SERVICE_TOKEN", "") or "")
        if not base_url.startswith("https://") or len(token) < 32:
            raise RuntimeError("engine_not_configured")

        media_repo = D1MediaRepository(env.DB)
        source = await media_repo.get_asset(job["account_id"], job["source_media_id"])
        if not source or source["deleted_at"] or not source["consent_active"]:
            raise RuntimeError("source_media_unavailable")

        identity_row = await db.first(
            """SELECT manifest_json FROM photo_identities
               WHERE id=? AND account_id=? AND deleted_at IS NULL""",
            (job["identity_id"], job["account_id"]),
        )
        if not identity_row:
            raise RuntimeError("identity_unavailable")
        manifest = json.loads(identity_row["manifest_json"])
        consent = manifest.get("consent", {})
        if (manifest.get("owner_account_id") != job["account_id"]
                or consent.get("granted") is not True
                or consent.get("purpose") != "photorealistic-live-swap"
                or job["mode"] not in manifest.get("requested_modes", [])):
            raise RuntimeError("identity_consent_invalid")
        photos = manifest.get("photos", [])
        if not photos or not isinstance(photos[0].get("media_id"), str):
            raise RuntimeError("identity_photo_missing")

        identity_asset = await media_repo.get_asset(
            job["account_id"], photos[0]["media_id"]
        )
        if not identity_asset or identity_asset["deleted_at"] or not identity_asset["consent_active"]:
            raise RuntimeError("identity_photo_unavailable")
        storage = _storage(env)
        source_bytes = await storage.get(source["storage_key"])
        identity_bytes = await storage.get(identity_asset["storage_key"])
        if len(source_bytes) > MAX_INPUT_BYTES or len(identity_bytes) > MAX_INPUT_BYTES:
            raise RuntimeError("input_too_large")
        validate_image(source_bytes, source["mime_type"])
        validate_image(identity_bytes, identity_asset["mime_type"])

        async with httpx.AsyncClient(timeout=120.0, follow_redirects=False) as client:
            headers = {"Authorization": f"Bearer {token}"}
            capability_response = await client.get(
                f"{base_url}/v1/capabilities", headers=headers
            )
            capability_response.raise_for_status()
            capability = capability_response.json()
            if capability.get("available") is not True or job["mode"] not in capability.get("qualified_modes", []):
                raise RuntimeError("engine_mode_not_qualified")
            await jobs.update_progress(job["id"], 15, "preparing")
            response = await client.post(
                f"{base_url}/v1/inference",
                params={"mode": job["mode"]},
                headers=headers,
                files={
                    "source": (source["original_filename"], source_bytes, source["mime_type"]),
                    "identity": (identity_asset["original_filename"], identity_bytes, identity_asset["mime_type"]),
                },
            )
            response.raise_for_status()
            output = response.content

        validate_image(output, "image/png")
        if len(output) > MAX_INPUT_BYTES:
            raise RuntimeError("output_too_large")
        await jobs.update_progress(job["id"], 90, "saving_result")
        result_key = f"processing-results/{job['id']}/{uuid.uuid4().hex}.png"
        await storage.put(result_key, output, "image/png")
        if not await jobs.mark_completed(job["id"], result_key, "image/png", len(output)):
            await storage.delete(result_key)
            raise RuntimeError("job_state_changed")
        message.ack()
        return True
    except (httpx.TimeoutException, httpx.NetworkError, httpx.RemoteProtocolError, httpx.HTTPStatusError) as exc:
        retryable = not isinstance(exc, httpx.HTTPStatusError) or exc.response.status_code == 429 or exc.response.status_code >= 500
        attempts = int(getattr(message, "attempts", 1) or 1)
        if retryable and attempts < 5:
            await jobs.requeue_for_retry(job["id"])
            message.retry(delaySeconds=min(30 * attempts, 180))
            return False
        await jobs.mark_failed(job["id"], "inference_service_unavailable")
        message.ack()
        return False
    except Exception as exc:
        error_code = str(exc) if str(exc) in {
            "engine_not_configured", "source_media_unavailable", "identity_unavailable",
            "identity_consent_invalid", "identity_photo_missing", "identity_photo_unavailable",
            "input_too_large", "engine_mode_not_qualified", "output_too_large",
            "job_state_changed",
        } else "inference_failed"
        attempts = int(getattr(message, "attempts", 1) or 1)
        permanent = error_code != "inference_failed"
        if not permanent and attempts < 5:
            await jobs.requeue_for_retry(job["id"])
            message.retry(delaySeconds=min(30 * attempts, 180))
            return False
        await jobs.mark_failed(job["id"], error_code)
        message.ack()
        return False
