"""Cloudflare Python Worker entrypoint for the D1/R2-backed API."""
from workers import WorkerEntrypoint, asgi

from app.cloudflare_app import app
from app.d1_media_repository import D1MediaRepository
from app.media_deletion_consumer import process_deletion_message


class Default(WorkerEntrypoint):
    async def fetch(self, request):
        return await asgi.fetch(app, request, self.env)

    async def queue(self, batch):
        for message in batch.messages:
            await process_deletion_message(
                message,
                self.env.DB,
                self.env.MEDIA,
            )

    async def scheduled(self, controller, env, ctx):
        # Recover jobs persisted in D1 if an upload/delete request could not
        # publish to the Queue, or if a previous queue delivery was exhausted.
        repository = D1MediaRepository(env.DB)
        pending = await repository.pending_deletions(limit=100)
        for item in pending:
            await env.MEDIA_DELETIONS.send({"media_id": item["media_id"]})
