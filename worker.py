"""Cloudflare Python Worker entrypoint for the D1/KV-backed API."""
import json
from datetime import datetime, timedelta, timezone
from workers import WorkerEntrypoint, asgi

from app.cloudflare_app import app
from app.d1_media_repository import D1MediaRepository
from app.d1_processing_job_repository import D1ProcessingJobRepository
from app.media_deletion_consumer import process_deletion_message
from app.processing_consumer import process_processing_message

PROCESSING_QUEUE = "speedy-live-processing-jobs-staging"
DELETION_QUEUE = "speedy-live-media-deletions-staging"


class Default(WorkerEntrypoint):
    async def fetch(self, request):
        return await asgi.fetch(app, request, self.env)

    async def queue(self, batch):
        queue_name = getattr(batch, "queue", "")
        converter = getattr(queue_name, "to_py", None)
        if callable(converter):
            queue_name = converter()
        debug = str(getattr(self.env, "DEBUG", "")).lower() == "true"

        for message in batch.messages:
            if queue_name == PROCESSING_QUEUE:
                await process_processing_message(message, self.env)
            elif queue_name == DELETION_QUEUE:
                completed = await process_deletion_message(
                    message,
                    self.env.DB,
                    self.env.MEDIA_KV,
                )
                if debug:
                    print(
                        "SPEEDY LIVE deletion acknowledged"
                        if completed
                        else "SPEEDY LIVE deletion retried or discarded"
                    )
            else:
                # Unknown queue bindings must never be interpreted as media deletion jobs.
                message.ack()
                if debug:
                    print(f"SPEEDY LIVE ignored unknown queue: {queue_name}")

    async def scheduled(self, controller, env, ctx):
        # Recover media deletion work that was persisted but not published.
        repository = D1MediaRepository(env.DB)
        pending = await repository.pending_deletions(limit=100)
        debug = str(getattr(env, "DEBUG", "")).lower() == "true"
        if debug:
            print(f"SPEEDY LIVE deletion recovery found {len(pending)} pending job(s)")
        for item in pending:
            await env.MEDIA_DELETIONS.send(
                json.dumps({"media_id": item["media_id"]}),
                contentType="text",
            )

        processing_queue = getattr(env, "MEDIA_PROCESSING", None)
        if processing_queue is not None:
            processing_jobs = D1ProcessingJobRepository(env.DB)
            stale_before = (
                datetime.now(timezone.utc) - timedelta(minutes=15)
            ).isoformat()
            recovered = await processing_jobs.recover_stale_processing(stale_before)
            queued = await processing_jobs.list_queued_for_dispatch(limit=100)
            if debug:
                print(
                    f"SPEEDY LIVE processing recovery reset {recovered} stale job(s); "
                    f"found {len(queued)} queued job(s)"
                )
            for item in queued:
                await processing_queue.send(
                    json.dumps({
                        "type": "processing_job",
                        "job_id": item["id"],
                        "schema_version": 1,
                    }),
                    contentType="text",
                )
